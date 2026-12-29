/** 편집 화면 한 벌의 가운데 — 칸들(`CellHandle`)과 저장(`EditSession`)·실행 취소 순서를 잇는다. React 밖의 것이라 화면이 다시
 *  그려져도 그대로다. 화면은 `subscribe`/`snapshot` 으로 바뀐 때만 안다. */
import type { Block, CellPatch, EditDoc, Notice, Saved } from "./api";
import { IdLedger, idMaker, newScreenId } from "./ids";
import type { Passage } from "./passage";
import { EditSession, type SessionPort } from "./session";
import { UndoOrder } from "./undo";

export interface Marks { canBold: boolean; bold: boolean; headings: boolean; lists: boolean }

/** 칸 하나 — 글 칸(편집기)·표·선택이 같은 약속을 지킨다 */
export interface CellHandle {
  key: string;
  read(): Block[];
  undo(): void;
  redo(): void;
  focus(where: "start" | "end" | "keep"): void;
  lock(locked: boolean): void;
  marks?(): Marks;
  bold?(): void;
  block?(to: "list" | "heading"): void;
  /** 나가지 않는 굵게를 푼다. 실제로 풀었으면 true. repeated = 같은 말이 앞에 또 있을 때 뒤의 것만 */
  dropBold?(block: string, phrase: string, repeated: boolean): boolean;
  passage?(): Passage | null;
}

const NO_MARKS: Marks = { canBold: false, bold: false, headings: false, lists: false };
const MAX_MESSAGES = 4;

export class Desk {
  readonly ids = new IdLedger();
  readonly newId: () => string;
  readonly session: EditSession;
  /** 화면에 남겨 둔 알림 문구 */
  messages: string[] = [];
  active: string | null = null;
  /** 이 글을 내려놓기로 했다(최신에 얹음·되돌림·버림) — 화면이 사라질 때 보내지도 보관하지도 않는다 */
  retired = false;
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
    screen: string = newScreenId(),
  ) {
    this.newId = idMaker(screen);
    this.order = doc.cells.filter((c) => c.state === "editable").map((c) => c.key);
    this.session = new EditSession({
      port,
      screen,
      version: doc.version,
      rev: doc.rev,
      working: doc.working !== null,
      read: (keys) => this.read(keys),
      onStatus: () => this.statusChanged(),
      onSaved: (out, asVersion) => {
        this.ids.learn(out.id_map);
        this.apply(out.notices, out.id_map);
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
  private statusChanged(): void {
    const locked = this.paused || this.session.status.kind === "locked";
    for (const c of this.cells.values()) c.lock(locked);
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
  get marks(): Marks {
    return (this.active && this.cells.get(this.active)?.marks?.()) || NO_MARKS;
  }
  passage(): Passage | null {
    return (this.active && this.cells.get(this.active)?.passage?.()) || null;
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
    if (this.session.status.kind === "locked") return;
    const key = way === "undo" ? this.undos.undo() : this.undos.redo();
    const cell = key ? this.cells.get(key) : undefined;
    if (cell) {
      cell[way]();
      cell.focus("keep");
    }
    this.emit();
  }
  bold(): void {
    this.settled(() => this.active && this.cells.get(this.active)?.bold?.(), true);
  }
  block(to: "list" | "heading"): void {
    this.settled(() => this.active && this.cells.get(this.active)?.block?.(to), true);
  }
  /** 화면에서 조합을 마치게 한 뒤 — [저장]·되돌리기·버리기 앞에 */
  finishTyping(): Promise<void> {
    return new Promise((done) => this.settled(done, true));
  }

  /** 저장하면서 빠진 꾸밈 — 굵게는 풀고 까닭을 보인다. 조합 중이면 끝난 뒤에 */
  private apply(notices: readonly Notice[], ids: Readonly<Record<string, string>>): void {
    if (!notices.length) return;
    this.settled(() => {
      for (const n of notices) {
        if (!n.message) continue;
        const cell = this.cells.get(n.cell);
        const title = this.doc.cells.find((c) => c.key === n.cell)?.title ?? "";
        if (n.code.startsWith("bold_")) {
          const dropped = cell?.dropBold?.(ids[n.block] ?? n.block, n.text, n.code === "bold_not_first");
          if (dropped) this.say(`${title}: “${n.text}” 굵게를 풀었습니다. ${n.message}`);
        } else this.say(title ? `${title}: ${n.message}` : n.message);
      }
    }, false);
  }
}
