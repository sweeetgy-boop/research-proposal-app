/** 문서 전체의 실행 취소 순서. 칸마다 자기 기록(편집기 history·표 값 기록)이 있고, 여기에는 **어느 칸의 차례인지**만 둔다 —
 *  어느 칸에 커서가 있든 마지막에 고친 것부터 되돌아간다. */
export class UndoOrder {
  private past: string[] = [];
  private future: string[] = [];

  /** 새 고침 하나 — 다시 실행할 것은 사라진다 */
  push(key: string): void {
    this.past.push(key);
    this.future = [];
  }
  undo(): string | null {
    const key = this.past.pop() ?? null;
    if (key !== null) this.future.push(key);
    return key;
  }
  redo(): string | null {
    const key = this.future.pop() ?? null;
    if (key !== null) this.past.push(key);
    return key;
  }
  /** 다음에 되돌릴 칸·다시 실행할 칸 */
  get last(): string | null {
    return this.past[this.past.length - 1] ?? null;
  }
  get next(): string | null {
    return this.future[this.future.length - 1] ?? null;
  }
}

/** 편집기를 쓰지 않는 칸(표·선택)의 값 기록. 같은 자리(`spot`)를 이어 치는 동안은 한 번에 되돌아간다 */
export class ValueHistory<T> {
  private past: T[] = [];
  private future: T[] = [];
  private last: { spot: string; at: number } | null = null;

  constructor(
    private readonly groupMs = 800,
    private readonly now: () => number = Date.now,
  ) {}

  /** 바꾸기 전 값을 적는다. 새 묶음이 시작됐으면 true (문서 전체 순서에도 적을 것) */
  record(before: T, spot: string): boolean {
    const at = this.now();
    const joined = this.last !== null && this.last.spot === spot && at - this.last.at < this.groupMs;
    this.last = { spot, at };
    if (joined) return false;
    this.past.push(before);
    this.future = [];
    return true;
  }
  undo(current: T): T {
    return this.step(this.past, this.future, current);
  }
  redo(current: T): T {
    return this.step(this.future, this.past, current);
  }
  private step(from: T[], to: T[], current: T): T {
    const value = from.pop();
    if (value === undefined) return current;
    to.push(current);
    this.last = null;
    return value;
  }
}
