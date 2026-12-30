/** 편집 화면 한 벌의 가운데 — 칸들(`CellHandle`)과 저장(`EditSession`)·실행 취소 순서를 잇는다. React 밖의 것이라 화면이 다시
 *  그려져도 그대로다. 화면은 `subscribe`/`snapshot` 으로 바뀐 때만 안다. */
import type { Block, CellPatch, EditDoc, Notice, Run, Saved } from "./api";
import { IdLedger, idMaker, newScreenId } from "./ids";
import type { MineCell } from "./kept";
import { plain, sameContent } from "./model";
import type { Passage, Replacement } from "./passage";
import type { Place } from "./places";
import { EditSession, type SessionPort } from "./session";
import { UndoOrder } from "./undo";

export interface Marks { canBold: boolean; bold: boolean; headings: boolean; lists: boolean }

/** 칸 안의 자리. nth = 표·선택 칸의 몇 번째 입력 자리인가 */
export interface Spot { from: number; to: number; nth?: number; bold?: boolean }

/** 입력 자리가 여럿인 칸(표·선택)의 자리 */
export function spotIn(box: HTMLElement | null, inputs: string): Spot | null {
  const at = document.activeElement;
  const nth = [...(box?.querySelectorAll<HTMLElement>(inputs) ?? [])].findIndex((x) => x === at);
  if (nth < 0) return null;
  return at instanceof HTMLTextAreaElement ? { nth, from: at.selectionStart, to: at.selectionEnd } : { nth, from: 0, to: 0 };
}
export function landIn(box: HTMLElement | null, inputs: string, { nth = 0, from, to }: Spot): void {
  const el = box?.querySelectorAll<HTMLElement>(inputs)[nth];
  el?.focus({ preventScroll: true });
  if (el instanceof HTMLTextAreaElement) el.setSelectionRange(from, to);
}

/** 칸 하나 — 글 칸(편집기)·표·선택이 같은 약속을 지킨다 */
export interface CellHandle {
  key: string;
  /** blanks = 빈 줄까지 — 화면을 새로 그릴 때만. 저장·보관에는 넣지 않는다 */
  read(blanks?: boolean): Block[];
  undo(): void;
  redo(): void;
  focus(where: "start" | "end" | "keep"): void;
  lock(locked: boolean): void;
  /** 커서가 이 칸에 있으면 그 자리, 없으면 null */
  spot(): Spot | null;
  /** 화면을 새로 그린 뒤 같은 자리로 — 이어 치던 글쇠가 갈 곳을 잃지 않게 */
  land(at: Spot): void;
  /** 그 문단의 끝에 커서를 둔다. 없어진 문단이면 false */
  goTo?(block: string): boolean;
  marks?(): Marks;
  bold?(): void;
  block?(to: "list" | "heading"): void;
  /** 나가지 않는 굵게를 푼다. 실제로 풀었으면 true. repeated = 같은 말이 앞에 또 있을 때 뒤의 것만 */
  dropBold?(block: string, phrase: string, repeated: boolean): boolean;
  /** 서버가 지우고 저장한 글자(`**` 등)를 이 문단에서도 지운다. 보낸 뒤 고쳤으면 그대로 둔다 */
  clean?(block: string, sent: string, stored: string): void;
  passage?(): Passage | null;
  /** 고른 문단들을 한 번에 바꾼다(실행 취소도 한 번). 하나라도 바꿀 수 없으면 아무것도 바꾸지 않고 까닭을 돌려준다 */
  replace?(changes: readonly Replacement[]): string;
  /** 문단 뒤에 보일 출처 번호 {지금 번호: 표시} — 글은 건드리지 않는다 */
  remark?(marks: ReadonlyMap<string, string>): void;
}

/** 조합이 끝난 뒤 편집기가 마지막 글자를 받아들일 틈 (prosemirror 는 20ms 뒤 읽는다) */
const CALM_MS = 60;
const NO_MARKS: Marks = { canBold: false, bold: false, headings: false, lists: false };
const MAX_MESSAGES = 4;
export const GONE = "고치는 사이 이 문단의 글이 바뀌어 적용하지 않았습니다. 지금 글로 다시 받아 주십시오.";

export class Desk {
  readonly ids = new IdLedger();
  readonly newId: () => string;
  readonly session: EditSession;
  /** 화면에 남겨 둔 알림 문구 */
  messages: string[] = [];
  active: string | null = null;
  /** 이미 보관함을 거쳐 내려놓았다 — 화면이 사라질 때 보내지도, 다시 보관하지도 않는다 */
  retired = false;
  /** 문단 뒤에 출처 번호를 보이는 문서 */
  readonly cited: boolean;
  /** 전에 자동 저장만 해 둔 칸 — 이 화면에서 고친 것이 아니다 */
  private earlier: ReadonlySet<string>;
  private readonly cells = new Map<string, CellHandle>();
  private readonly order: string[];
  private readonly undos = new UndoOrder();
  private readonly listeners = new Set<() => void>();
  private composing = false;
  /** 조합이 막 끝났다 — 마지막 글자가 아직 글에 들어오지 않았을 수 있다 */
  private calming: ReturnType<typeof setTimeout> | null = null;
  private waiting: (() => void)[] = [];
  /** AI 고치기 패널을 열어 두었다 — 화면을 새로 그리면 적던 요청과 받은 후보가 사라진다 */
  private aside = false;
  /** 서버의 글이 바뀌어 화면의 글이 옛것인 칸 — 새로 그릴 때까지 고치지 않는다 */
  private outdated: ReadonlySet<string> = new Set();
  /** 이 화면의 저장이 서버에 넣은 칸의 글 */
  private readonly landed = new Map<string, readonly Block[]>();
  private tick = 0;
  onSaved: (out: Saved, asVersion: boolean) => void = () => undefined;

  constructor(
    readonly doc: EditDoc,
    port: SessionPort,
    readonly screen: string = newScreenId(),
    /** 앞 화면에서 커서가 있던 자리 */
    private readonly landing: { key: string; at: Spot } | null = null,
  ) {
    this.newId = idMaker(screen);
    this.earlier = new Set(doc.working?.cells);
    this.cited = doc.cells.some((c) => c.blocks.some((b) => b.kind === "paragraph" && !!b.mark));
    this.order = doc.cells.filter((c) => c.state === "editable").map((c) => c.key);
    this.session = new EditSession({
      port,
      screen,
      version: doc.version,
      rev: doc.rev,
      working: doc.working !== null,
      read: (keys) => this.read(keys),
      onStatus: () => this.statusChanged(),
      onSaved: (out, asVersion, sent) => {
        for (const c of sent) this.landed.set(c.key, c.blocks);
        this.ids.learn(out.id_map);
        if (asVersion) this.earlier = new Set();
        this.apply(out.notices, out.id_map, sent);
        this.onSaved(out, asVersion);
      },
    });
  }

  // ── 화면에 알리기 ────────────────────────────────────
  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  snapshot = (): number => this.tick;
  private emit(): void {
    this.tick += 1;
    for (const l of this.listeners) l();
  }
  private paused = false;
  /** 문서를 통째로 바꾸는 동안(되돌리기·버리기) 글을 못 치게 — 그 사이 친 글이 사라지지 않게 */
  pause(on: boolean): void {
    this.paused = on;
    this.statusChanged();
  }
  /** 지금은 글을 바꿀 수 없다 — 입력뿐 아니라 단추와 단축키도 */
  get shut(): boolean {
    return this.paused || this.session.status.kind === "locked";
  }
  private statusChanged(): void {
    const lock = () => {
      for (const c of this.cells.values()) c.lock(this.shut || this.outdated.has(c.key));
    };
    // 조합 중에 잠그면 치던 글자가 깨진다 — 잠그는 것은 기다린다
    if (this.shut) this.settled(lock, false);
    else lock();
    this.emit();
  }
  say(message: string): void {
    this.messages = [...this.messages.filter((m) => m !== message), message].slice(-MAX_MESSAGES);
    this.emit();
  }
  hush(): void {
    this.messages = [];
    this.emit();
  }

  // ── 칸 ─────────────────────────────────────────────
  add(handle: CellHandle): () => void {
    this.cells.set(handle.key, handle);
    if (this.landing?.key === handle.key) handle.land(this.landing.at);
    return () => {
      if (this.cells.get(handle.key) === handle) this.cells.delete(handle.key);
    };
  }
  read(keys: readonly string[], blanks = false): CellPatch[] {
    return keys.flatMap((key) => {
      const cell = this.cells.get(key);
      return cell ? [{ key, blocks: cell.read(blanks) }] : [];
    });
  }
  /** 이 화면에서 고친 칸을 보이는 그대로(빈 줄까지) — 새로 그린 화면에 옮겨 놓을 것 */
  moving(): MineCell[] {
    return this.read([...this.session.mine], true).map((c) => ({ ...c, own: true }));
  }
  /** 앞 화면에서 보낸 내 저장이 뒤늦게 닿아 서버가 앞섰다. 새로 그릴 때까지, 여기서 고치던 칸의 자동 저장은 서버의 번호로 이어 가고
   *  화면의 글이 옛것이 된 칸은 잠근다(옛 글로 덮지 않게). 고치던 칸이 바뀌었으면 잇지 않는다 — 견주어 고를 일이다 */
  follow(server: EditDoc): void {
    const known = new Map(this.known().cells.map((c) => [c.key, c.blocks]));
    const moved = server.cells.filter((c) => c.state === "editable" && !sameContent(c.blocks, known.get(c.key) ?? [])).map((c) => c.key);
    if (server.version !== this.session.version || moved.some((k) => this.session.mine.has(k))) return;
    if (!this.session.catchUp(server)) return;
    this.outdated = new Set(moved);
    this.statusChanged();
  }
  /** 이 화면이 마지막으로 안 서버의 글 — 연 글에 이 화면의 저장이 넣은 것까지. 저장했어도 번호가 그대로면 서버의 글은 연 글 그대로다
   *  (다듬으니 같은 글이었다) */
  known(): EditDoc {
    if (this.session.version === this.doc.version && this.session.rev === this.doc.rev) return this.doc;
    return { ...this.doc, cells: this.doc.cells.map((c) => ({ ...c, blocks: [...(this.landed.get(c.key) ?? c.blocks)] })) };
  }
  /** 버전으로 저장하지 않은 내 글 전부 — 충돌에서 "내 글" */
  mine(): MineCell[] {
    const own = this.session.mine;
    return this.read(this.order.filter((k) => own.has(k) || this.earlier.has(k))).map((c) => ({ ...c, own: own.has(c.key) }));
  }
  /** 서버에 닿았는지 확실하지 않은 글이 있으면 내 글 전부, 없으면 빈 목록 — 화면을 내려놓을 때 보관할 것 */
  loose(): MineCell[] {
    return this.session.unsent || this.session.halted ? this.mine() : [];
  }
  changed(key: string): void {
    this.session.touched(key);
  }
  recorded(key: string): void {
    this.undos.push(key);
    this.emit();
  }
  /** 커서나 굵게 상태가 바뀌었다 — 도구 막대만 다시 그린다 */
  moved(): void {
    this.emit();
  }
  entered(key: string): void {
    this.active = key;
    this.emit();
  }
  /** 이웃한 고칠 수 있는 칸으로. 더 없으면 false */
  step(key: string, by: 1 | -1): boolean {
    for (let i = this.order.indexOf(key) + by; i >= 0 && i < this.order.length; i += by) {
      const next = this.cells.get(this.order[i]!);
      if (next) {
        next.focus(by > 0 ? "start" : "end");
        return true;
      }
    }
    return false;
  }
  /** 그 자리에 커서를 둔다 — 고칠 수 없는 칸이면 false */
  goTo({ key, block }: Place): boolean {
    const cell = this.cells.get(key);
    if (!cell) return false;
    if (block === undefined || !cell.goTo?.(block)) cell.focus("start");
    return true;
  }
  /** 지금 커서가 있는 칸과 자리 */
  spot(): { key: string; at: Spot } | null {
    for (const [key, cell] of this.cells) {
      const at = cell.spot();
      if (at) return { key, at };
    }
    return null;
  }
  get marks(): Marks {
    return (this.active && this.cells.get(this.active)?.marks?.()) || NO_MARKS;
  }
  passage(): Passage | null {
    return (this.active && this.cells.get(this.active)?.passage?.()) || null;
  }

  /** 커서가 있는 칸을 AI 로 고칠 수 있는가. 아직 어느 칸에도 들어가지 않았으면 null */
  get rewritable(): boolean | null {
    const cell = this.active && this.doc.cells.find((c) => c.key === this.active);
    return cell ? (cell.shape === "line" || cell.shape === "lines") && cell.allow.ai !== false : null;
  }
  /** 조합을 마치게 한 뒤 고른 문단 */
  async picked(): Promise<Passage | null> {
    await this.finishTyping();
    return this.rewritable ? this.passage() : null;
  }
  /** 고친 글 넣기 — 넣지 못했으면 까닭 */
  async replace(key: string, changes: readonly Replacement[]): Promise<string> {
    await this.finishTyping();
    if (this.shut || this.outdated.has(key) || this.session.status.kind === "gone") return "지금은 이 문서를 고칠 수 없어 적용하지 않았습니다.";
    if (this.session.status.kind === "conflict") return "다른 화면에서 고친 글이 있어 적용하지 않았습니다. 위의 안내에서 어느 글을 쓸지 먼저 골라 주십시오.";
    const cell = this.cells.get(key);
    const why = cell?.replace ? cell.replace(changes) : GONE;
    if (!why) cell?.focus("keep");
    return why;
  }

  // ── 조합 중인 한글 ───────────────────────────────────
  setComposing(on: boolean): void {
    const was = this.composing;
    this.composing = on;
    this.session.setComposing(on);
    if (on || was) {
      if (this.calming !== null) clearTimeout(this.calming);
      this.calming = null;
    }
    if (on || !was) return; // 조합하지 않던 칸에서 초점이 나간 것
    this.calming = setTimeout(() => {
      this.calming = null;
      this.release();
    }, CALM_MS);
  }
  /** 조합 중이거나, 막 끝나 마지막 글자가 아직 글에 없을 수 있다 */
  private get typing(): boolean {
    return this.composing || this.calming !== null;
  }
  private release(): void {
    const run = this.waiting;
    this.waiting = [];
    for (const go of run) go();
  }
  setAside(open: boolean): void {
    this.aside = open;
    if (!open && !this.typing) this.release();
  }
  /** 사람이 하던 것을 **끊지 않고** 화면을 새로 그려도 되는 때까지 — 조합이 저절로 끝나고 마지막 글자가 담길 때까지. 돌아온 직후
   *  기다림 없이(await 없이) 그려야 한다: 그 사이에는 글쇠가 끼어들 수 없다 */
  async quiet(): Promise<void> {
    while (this.typing || this.aside) await new Promise<void>((done) => this.waiting.push(done));
  }
  /** 조합 중이면 끝난 뒤에 한다 — `commit` 이면 조합을 바로 마치게 한다(단추를 눌렀을 때) */
  private settled(go: () => void, commit: boolean): void {
    if (!this.typing) return go();
    this.waiting.push(go);
    if (!commit || !this.composing) return;
    const at = document.activeElement;
    if (at instanceof HTMLElement) {
      at.blur();
      at.focus({ preventScroll: true });
    }
  }

  // ── 동작 ───────────────────────────────────────────
  /** 되돌릴 차례인 칸이 있고, 옛 글이 되어 잠긴 칸이 아니다 */
  private free(key: string | null): boolean {
    return key !== null && !this.outdated.has(key);
  }
  get canUndo(): boolean {
    return this.free(this.undos.last);
  }
  get canRedo(): boolean {
    return this.free(this.undos.next);
  }
  undo(): void {
    this.settled(() => this.travel("undo"), true);
  }
  redo(): void {
    this.settled(() => this.travel("redo"), true);
  }
  private travel(way: "undo" | "redo"): void {
    if (!(way === "undo" ? this.canUndo : this.canRedo) || this.shut) return;
    const key = way === "undo" ? this.undos.undo() : this.undos.redo();
    const cell = key ? this.cells.get(key) : undefined;
    if (cell) {
      cell[way]();
      cell.focus("keep");
    }
    this.emit();
  }
  bold(): void {
    this.settled(() => !this.shut && this.active && this.cells.get(this.active)?.bold?.(), true);
  }
  block(to: "list" | "heading"): void {
    this.settled(() => !this.shut && this.active && this.cells.get(this.active)?.block?.(to), true);
  }
  /** 화면에서 조합을 마치게 한 뒤 — [저장]·되돌리기·버리기 앞에 */
  finishTyping(): Promise<void> {
    return new Promise((done) => this.settled(done, true));
  }

  /** 새 버전의 출처 번호로 — 조합 중이면 끝난 뒤에 */
  remark(doc: EditDoc): void {
    this.settled(() => {
      for (const c of doc.cells) this.cells.get(c.key)?.remark?.(new Map(c.blocks.flatMap((b) => (b.kind === "paragraph" ? [[b.id, b.mark ?? ""] as const] : []))));
    }, false);
  }

  /** 저장하면서 빠진 꾸밈 — 굵게는 풀고 까닭을 보인다. 조합 중이면 끝난 뒤에 */
  private apply(notices: readonly Notice[], ids: Readonly<Record<string, string>>, sent: readonly CellPatch[]): void {
    const runsOf = (n: Notice): readonly Run[] | null => {
      const block = sent.find((c) => c.key === n.cell)?.blocks.find((b) => b.id === n.block);
      return block?.kind === "paragraph" ? block.runs : null;
    };
    if (!notices.length) return;
    this.settled(() => {
      for (const n of notices) {
        if (!n.message) continue;
        const cell = this.cells.get(n.cell);
        const before = n.code === "text_cleaned" ? runsOf(n) : null;
        if (before) cell?.clean?.(ids[n.block] ?? n.block, plain(before), n.text);
        const title = this.doc.cells.find((c) => c.key === n.cell)?.title ?? "";
        if (n.code.startsWith("bold_")) {
          const dropped = cell?.dropBold?.(ids[n.block] ?? n.block, n.text, n.code === "bold_not_first");
          if (dropped) this.say(`${title}: “${n.text}” 굵게를 풀었습니다. ${n.message}`);
        } else this.say(title ? `${title}: ${n.message}` : n.message);
      }
    }, false);
  }
}
