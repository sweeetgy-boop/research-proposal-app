/** 편집 화면 한 벌의 가운데 — 칸들(`CellHandle`)과 저장(`EditSession`)·실행 취소 순서를 잇는다. React 밖의 것이라 화면이 다시
 *  그려져도 그대로다. 화면은 `subscribe`/`snapshot` 으로 바뀐 때만 안다. */
import type { Block, CellPatch, EditDoc, Notice, Run, Saved } from "./api";
import { IdLedger, idMaker, newScreenId } from "./ids";
import type { MineCell } from "./kept";
import { plain } from "./model";
import type { Passage, Replacement } from "./passage";
import { EditSession, type SessionPort } from "./session";
import { UndoOrder } from "./undo";

export interface Marks { canBold: boolean; bold: boolean; headings: boolean; lists: boolean }

/** 칸 안의 자리. nth = 표·선택 칸의 몇 번째 입력 자리인가 */
export interface Spot { from: number; to: number; nth?: number }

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
  read(): Block[];
  undo(): void;
  redo(): void;
  focus(where: "start" | "end" | "keep"): void;
  lock(locked: boolean): void;
  /** 커서가 이 칸에 있으면 그 자리, 없으면 null */
  spot(): Spot | null;
  /** 화면을 새로 그린 뒤 같은 자리로 — 이어 치던 글쇠가 갈 곳을 잃지 않게 */
  land(at: Spot): void;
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
  private waiting: (() => void)[] = [];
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
    for (const c of this.cells.values()) c.lock(this.shut);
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
  read(keys: readonly string[]): CellPatch[] {
    return keys.flatMap((key) => {
      const cell = this.cells.get(key);
      return cell ? [{ key, blocks: cell.read() }] : [];
    });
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
    if (this.shut || this.session.status.kind === "gone") return "지금은 이 문서를 고칠 수 없어 적용하지 않았습니다.";
    if (this.session.status.kind === "conflict") return "다른 화면에서 고친 글이 있어 적용하지 않았습니다. 위의 안내에서 어느 글을 쓸지 먼저 골라 주십시오.";
    const cell = this.cells.get(key);
    const why = cell?.replace ? cell.replace(changes) : GONE;
    if (!why) cell?.focus("keep");
    return why;
  }

  // ── 조합 중인 한글 ───────────────────────────────────
  setComposing(on: boolean): void {
    this.composing = on;
    this.session.setComposing(on);
    if (on || !this.waiting.length) return;
    // 편집기가 마지막 글자를 받아들인 다음에 (prosemirror 는 조합이 끝나고 20ms 뒤 읽는다)
    setTimeout(() => {
      if (this.composing) return;
      const run = this.waiting;
      this.waiting = [];
      for (const go of run) go();
    }, 60);
  }
  /** 조합 중이면 끝난 뒤에 한다 — `commit` 이면 조합을 바로 마치게 한다(단추를 눌렀을 때) */
  private settled(go: () => void, commit: boolean): void {
    if (!this.composing) return go();
    this.waiting.push(go);
    if (!commit) return;
    const at = document.activeElement;
    if (at instanceof HTMLElement) {
      at.blur();
      at.focus({ preventScroll: true });
    }
  }

  // ── 동작 ───────────────────────────────────────────
  get canUndo(): boolean {
    return this.undos.canUndo;
  }
  get canRedo(): boolean {
    return this.undos.canRedo;
  }
  undo(): void {
    this.settled(() => this.travel("undo"), true);
  }
  redo(): void {
    this.settled(() => this.travel("redo"), true);
  }
  private travel(way: "undo" | "redo"): void {
    if (this.shut) return;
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
