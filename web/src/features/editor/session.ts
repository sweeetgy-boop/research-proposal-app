/** 저장 줄 세우기 — 자동 저장·[저장]·다시 잇기 (계약 editor.md 4·5절). 화면도 편집기도 모른다: 보낼 글은 `read` 로 얻고
 *  결과는 `onSaved`·`onStatus` 로 알린다. **받은 응답으로 글을 바꾸지 않는다** — 응답에는 글이 없다.
 *
 *  - 요청은 한 번에 하나(자동 저장·[저장]·버리기 모두 한 줄). 보내는 동안 고친 칸은 다음 차례에 간다.
 *  - `late` 는 "이 요청으로는 아무것도 저장되지 않았다" — 저장된 것으로 치지 않고 지금 글을 다시 보낸다.
 *  - 멈추고 1.5초 뒤, 쉬지 않고 쳐도 20초마다. **한글을 조합하는 동안에는 미룬다** — 다만 한국어 입력기는 마지막 글자를 다음
 *    글쇠까지 조합 상태로 두므로, 손을 뗀 지 5초가 지나면 조합 중이어도 보낸다(읽기만 하므로 조합은 깨지지 않는다).
 *  - 보내지 못하면 글은 그대로 두고 점점 늦춰 다시 보낸다. 충돌·잠김·로그인 풀림은 사람이 고를 때까지 멈춘다. */
import { isApiError } from "@/api/client";
import type { CellPatch, Conflict, SaveBody, Saved } from "./api";

export const IDLE_MS = 1_500;
export const LONGEST_MS = 20_000;
export const OPEN_COMPOSITION_MS = 5_000;
/** 조합이 끝난 뒤 편집기가 마지막 글자를 받아들일 틈 */
const SETTLE_MS = 60;
const RETRY_MS = [2_000, 4_000, 8_000, 15_000, 30_000];
/** 늦게 닿아 버려졌다는 답을 잇달아 받을 때 곧바로 다시 보내는 횟수 — 넘으면 끊긴 때처럼 쉬었다 보낸다 */
const LATE_TRIES = 3;
/** 떠나면서 보내는 요청의 몸통 상한(브라우저 규칙 64KB) — 넘으면 보통 요청으로 */
const KEEPALIVE_BYTES = 60_000;

export type Status =
  | { kind: "clean" }
  | { kind: "dirty" }
  | { kind: "saving" }
  | { kind: "auto"; at: string }
  | { kind: "offline"; detail: string }
  | { kind: "login" }
  | { kind: "conflict"; conflict: Conflict | null; detail: string }
  | { kind: "locked"; detail: string }
  | { kind: "rejected"; detail: string }
  | { kind: "gone"; detail: string };

/** 사람이 고르기 전에는 스스로 보내지 않는 상태 */
const HALTED = new Set<Status["kind"]>(["conflict", "locked", "login", "gone"]);

export interface SessionPort {
  autosave(body: SaveBody, opts?: { keepalive?: boolean }): Promise<Saved>;
  version(body: SaveBody): Promise<Saved>;
}

export interface SessionOptions {
  port: SessionPort;
  screen: string;
  version: number;
  rev: number;
  /** 서버에 자동 저장해 둔(아직 버전이 아닌) 글이 있는가 */
  working: boolean;
  read: (keys: readonly string[]) => CellPatch[];
  onStatus: () => void;
  /** sent = 이 요청에 실어 보낸 글 */
  onSaved: (out: Saved, asVersion: boolean, sent: readonly CellPatch[]) => void;
}

export type VersionResult = { ok: true; version: number; created: boolean } | { ok: false };

function toConflict(value: unknown): Conflict | null {
  const c = value as Partial<Conflict> | undefined;
  if (!c || typeof c.version !== "number" || typeof c.rev !== "number") return null;
  return {
    kind: c.kind === "working" ? "working" : "version",
    version: c.version,
    rev: c.rev,
    saved_at: c.saved_at ?? "",
    by: c.by === "ai" || c.by === "person" ? c.by : "unknown",
    cells: Array.isArray(c.cells) ? c.cells : [],
  };
}

export class EditSession {
  status: Status;
  version: number;
  rev: number;
  /** 버전으로 저장하지 않은 고침이 서버의 자동 저장에 있다 */
  working: boolean;
  /** 이 화면이 (마지막 버전 뒤로) 고친 칸 */
  readonly mine = new Set<string>();
  private readonly dirty = new Set<string>();
  private inFlight: { keys: string[]; done: Promise<unknown> } | null = null;
  private seq = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private firstAt = 0;
  private lastAt = 0;
  private due = false;
  private failures = 0;
  private composing = false;
  private stopped = false;
  /** 혼자 보내도 서버가 받지 않은 칸 — 고칠 때까지 다시 보내지 않는다. 다른 칸의 자동 저장은 막지 않는다 */
  private readonly refused = new Map<string, string>();
  /** 여럿을 함께 보냈다가 거절됐다 — 한 칸씩 보내 어느 칸인지 가린다 */
  private apart = false;
  private late = 0;

  constructor(private readonly o: SessionOptions) {
    this.version = o.version;
    this.rev = o.rev;
    this.working = o.working;
    this.status = { kind: "clean" };
  }

  /** 서버에 아직 닿지 않은 글이 있는가 — 나가려 할 때 붙잡는 기준 */
  get unsent(): boolean {
    return this.dirty.size > 0 || this.inFlight !== null;
  }
  /** 이 화면의 저장이 `doc` 을 읽은 뒤에 더 갔거나 가는 중인가 */
  ahead(doc: { version: number; rev: number }): boolean {
    return this.inFlight !== null || this.version > doc.version || this.rev > doc.rev;
  }
  /** 앞 화면에서 보낸 **내** 저장이 뒤늦게 닿아 서버가 앞섰다 — 그 번호를 이어받는다. 화면을 새로 그릴 때까지 기다리는 동안의 자동
   *  저장이 제 글과 부딪히지 않게. 보내는 중이면 그 답이 정한다 */
  catchUp(doc: { version: number; rev: number }): boolean {
    if (this.inFlight || this.halted) return false;
    this.version = doc.version;
    this.rev = doc.rev;
    this.working = true;
    return true;
  }
  /** 이 화면의 저장 뒤로 아무도 쓰지 않았다 — 서버의 글이 화면과 달라도 서버가 다듬은 내 글이다 */
  latest(doc: { version: number; rev: number }): boolean {
    return this.version === doc.version && this.rev === doc.rev;
  }
  /** 내가 고치던 칸이 서버에서도 바뀌었다 — 고를 때까지 멈추고 까닭을 보인다 */
  clash(): void {
    this.disarm();
    if (this.status.kind !== "conflict") this.set({ kind: "conflict", conflict: null, detail: "" });
  }
  private get sendable(): string[] {
    return [...this.dirty].filter((k) => !this.refused.has(k));
  }
  get halted(): boolean {
    return HALTED.has(this.status.kind);
  }
  /** [저장]으로 새 버전이 생길 것이 있는가 */
  get unversioned(): boolean {
    return this.unsent || this.working;
  }

  start(): void {
    this.stopped = false;
    if (this.dirty.size) this.arm();
  }
  stop(): void {
    this.stopped = true;
    this.disarm();
  }

  touched(key: string): void {
    const now = Date.now();
    if (!this.dirty.size) this.firstAt = now;
    this.dirty.add(key);
    this.mine.add(key);
    this.refused.delete(key);
    this.lastAt = now;
    if (this.halted) return;
    if (this.status.kind !== "saving" && this.status.kind !== "offline") this.set({ kind: "dirty" });
    if (this.status.kind !== "offline") this.arm();
  }

  setComposing(on: boolean): void {
    this.composing = on;
    if (on || !this.due) return;
    this.due = false;
    this.arm(SETTLE_MS);
  }

  /** 앞의 요청이 끝날 때까지 — 저장은 한 줄로 서서 하나씩 간다 */
  async turn(): Promise<void> {
    while (this.inFlight) await this.inFlight.done;
  }

  /** 지금 보낸다(조합을 기다리지 않는다). 다 닿았으면 true */
  async flush(): Promise<boolean> {
    this.disarm();
    await this.turn();
    for (let i = this.dirty.size + LATE_TRIES; i > 0 && !this.halted && this.sendable.length; i--) {
      await this.request(false);
      await this.turn();
      if (this.failures) break;
    }
    return !this.unsent;
  }

  /** 끊긴 뒤 [지금 다시 시도]·다시 로그인한 뒤·잠김이 풀린 뒤 */
  resume(): Promise<boolean> {
    if (this.status.kind === "conflict" || this.status.kind === "gone") return Promise.resolve(false);
    this.failures = 0;
    this.set({ kind: this.dirty.size ? "dirty" : "clean" });
    return this.flush();
  }

  /** [저장] — 자동 저장해 둔 것까지 한 버전으로. 늦었다는 답은 저장된 것이 아니다 — 지금 글로 다시 저장한다 */
  async save(): Promise<VersionResult> {
    this.disarm();
    await this.turn();
    this.failures = 0;
    this.refused.clear();
    const before = this.version;
    for (let i = 0; i < LATE_TRIES && !this.halted; i++) {
      const out = await this.request(true);
      if (out && !out.late) {
        if (this.dirty.size) this.arm();
        return { ok: true, version: out.version, created: out.version !== before };
      }
      // 글이 많아 한 번에 못 보낸다(413) — 칸마다 자동 저장한 뒤 빈 몸통으로 버전을 만든다
      if (!out && !(this.apart && (await this.flush()))) break;
    }
    if (this.dirty.size && !this.failures && !this.halted && this.sendable.length) this.arm();
    return { ok: false };
  }

  /** 저장이 아닌 일(버리기·되돌리기·남은 글 지우기)도 같은 줄에 선다. 받은 번호로 이어 간다 */
  async exclusive<T extends { version: number; rev: number }>(work: (at: { version: number; rev: number }) => Promise<T>): Promise<T> {
    this.disarm();
    await this.turn();
    const call = work({ version: this.version, rev: this.rev });
    this.inFlight = { keys: [], done: call.catch(() => undefined) };
    try {
      const out = await call;
      this.version = out.version;
      this.rev = out.rev;
      return out;
    } finally {
      this.inFlight = null;
      if (this.sendable.length && !this.halted) this.arm();
    }
  }

  /** 화면을 떠날 때 — 글을 **지금** 읽어 두고(곧 편집기가 사라진다) 앞의 요청이 끝나면 보낸다.
   *  dying = 창이 닫히는 중: 기다릴 수 없으니 보내는 중이던 칸까지 담아 바로 보낸다(차례 번호가 커서 서버가 순서를 가린다) */
  async leave(dying = false): Promise<boolean> {
    this.disarm();
    const keys = [...new Set([...(this.inFlight?.keys ?? []), ...this.dirty])];
    if (!keys.length) return true;
    if (this.halted) return false;
    const cells = this.o.read(keys);
    if (!dying) await this.turn();
    for (const k of keys) this.dirty.delete(k);
    try {
      for (let i = 0; i < LATE_TRIES; i++) {
        const call = this.autosave({ ...this.body([]), cells });
        this.inFlight = { keys, done: call.catch(() => undefined) };
        const out = await call.finally(() => (this.inFlight = null));
        this.version = out.version;
        this.rev = out.rev;
        if (!out.late) return true;
      }
    } catch {
      /* 아래에서 되돌려 놓는다 */
    }
    for (const k of keys) this.dirty.add(k);
    return false;
  }

  // ── 안쪽 ────────────────────────────────────────────
  private set(status: Status): void {
    this.status = status;
    this.o.onStatus();
  }
  private disarm(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
  private arm(delay = Math.max(0, Math.min(IDLE_MS, this.firstAt + LONGEST_MS - Date.now()))): void {
    this.disarm();
    if (this.stopped) return;
    this.timer = setTimeout(() => this.tick(), delay);
  }
  private tick(): void {
    this.timer = null;
    if (this.halted || !this.sendable.length || this.inFlight) return; // 보내는 중이면 끝난 뒤 다시 잰다
    const rested = Date.now() - this.lastAt;
    if (this.composing && rested < OPEN_COMPOSITION_MS) {
      this.due = true;
      this.arm(OPEN_COMPOSITION_MS - rested);
      return;
    }
    this.due = false;
    void this.send();
  }
  private body(keys: readonly string[]): SaveBody {
    return { base_version: this.version, base_rev: this.rev, screen: this.o.screen, seq: ++this.seq, cells: this.o.read(keys) };
  }
  /** 떠나는 중에도 끝까지 가게 — 몸통이 작을 때만(브라우저 규칙) */
  private autosave(body: SaveBody): Promise<Saved> {
    const small = new Blob([JSON.stringify(body)]).size < KEEPALIVE_BYTES;
    return this.o.port.autosave(body, small ? { keepalive: true } : {});
  }
  private async send(): Promise<void> {
    await this.request(false);
    if (this.failures || this.halted || !this.sendable.length) return;
    this.arm(this.apart || this.late ? 0 : undefined);
  }

  private async request(asVersion: boolean): Promise<Saved | null> {
    const ready = asVersion ? [...this.dirty] : this.sendable;
    const keys = !asVersion && this.apart ? ready.slice(0, 1) : ready;
    const body = this.body(keys);
    for (const k of keys) this.dirty.delete(k);
    if (!this.failures) this.set({ kind: "saving" });
    const call = asVersion ? this.o.port.version(body) : this.autosave(body);
    this.inFlight = { keys, done: call.catch(() => undefined) };
    try {
      const out = await call;
      this.inFlight = null;
      this.failures = 0;
      this.version = out.version;
      this.rev = out.rev;
      if (out.late) return this.tooLate(out, keys);
      this.late = 0;
      if (this.apart && !this.sendable.length) this.apart = false;
      if (asVersion) {
        this.refused.clear();
        this.mine.clear();
        for (const k of this.dirty) this.mine.add(k);
      }
      this.working = asVersion ? false : this.working || keys.length > 0;
      if (this.dirty.size) this.firstAt = Date.now();
      this.o.onSaved(out, asVersion, body.cells);
      const refused = [...this.refused.values()][0];
      if (this.sendable.length) this.set({ kind: "dirty" });
      else if (refused) this.set({ kind: "rejected", detail: refused });
      else this.set(asVersion ? { kind: "clean" } : { kind: "auto", at: out.saved_at });
      return out;
    } catch (error) {
      this.inFlight = null;
      for (const k of keys) this.dirty.add(k);
      this.fail(error, keys, asVersion);
      return null;
    }
  }

  /** 이 요청으로는 아무것도 저장되지 않았다 — 받은 번호를 적용하고 같은 칸을 새 차례로 다시 보낸다 */
  private tooLate(out: Saved, keys: readonly string[]): Saved {
    for (const k of keys) this.dirty.add(k);
    this.o.onSaved(out, false, []);
    this.late += 1;
    if (this.late >= LATE_TRIES) {
      this.late = 0;
      this.rest("");
    } else this.set({ kind: "dirty" });
    return out;
  }

  /** 닿지 않았다 — 점점 늦춰 다시 */
  private rest(detail: string): void {
    const wait = RETRY_MS[Math.min(this.failures, RETRY_MS.length - 1)]!;
    this.failures += 1;
    this.set({ kind: "offline", detail });
    this.disarm();
    if (!this.stopped) this.timer = setTimeout(() => void this.send(), wait);
  }

  private fail(error: unknown, keys: readonly string[], asVersion: boolean): void {
    const status = isApiError(error) ? error.status : 0;
    const detail = isApiError(error) ? error.problem.detail : "";
    const code = isApiError(error) ? error.problem.code : undefined;
    if (status === 409 && code === "edit_conflict") {
      this.set({ kind: "conflict", conflict: toConflict(isApiError(error) ? error.problem.conflict : null), detail });
    } else if (status === 409) this.set({ kind: "locked", detail });
    else if (status === 401 || status === 403) this.set({ kind: "login" });
    else if (status === 404) this.set({ kind: "gone", detail });
    else if (status >= 400 && status < 500 && status !== 408 && status !== 429) {
      this.failures = 0;
      if (keys.length > 1 && (!asVersion || status === 413)) this.apart = true;
      else if (!asVersion) for (const k of keys) this.refused.set(k, detail);
      this.set({ kind: "rejected", detail });
    } else this.rest(status >= 500 ? detail : "");
  }
}
