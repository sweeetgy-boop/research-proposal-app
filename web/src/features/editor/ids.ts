/** 문단 번호 장부 (계약 editor.md "문단 번호와 근거").
 *  저장하면 서버의 번호가 바뀐다(`id_map`). 편집기 안의 번호를 바꾸면 그 문단이 다시 그려져 한글 조합이 깨지므로
 *  **편집기는 그대로 두고** 옛 번호 → 지금 번호를 여기 적어 두었다가 보낼 때만 바꾼다. */
export class IdLedger {
  private readonly now = new Map<string, string>();

  /** 편집기의 번호 → 서버가 지금 아는 번호 */
  current(id: string): string {
    return this.now.get(id) ?? id;
  }

  /** 서버가 이미 아는 번호인가 (저장된 적이 있다) — 나눔 표시(`from`)를 더 보낼 필요가 없다 */
  known(id: string): boolean {
    return this.now.has(id);
  }

  /** 저장 응답의 `id_map` 을 적는다. 같은 응답을 두 번 적어도 결과가 같다 */
  learn(map: Readonly<Record<string, string>>): void {
    const next = new Map<string, string>();
    for (const [mine, server] of this.now) next.set(mine, map[server] ?? server);
    for (const [before, after] of Object.entries(map)) if (!next.has(before)) next.set(before, after);
    for (const [k, v] of next) this.now.set(k, v);
  }
}

/** 화면이 만드는 문단 번호 — `n:` 으로 시작, 40자까지, 한 문서 안에서 겹치지 않게 */
export function idMaker(screen: string): () => string {
  let n = 0;
  return () => `n:${screen}:${(++n).toString(36)}`;
}

/** 화면을 열 때마다 만드는 임의 글자 (영문·숫자, 12자) */
export function newScreenId(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(12));
  return Array.from(bytes, (b) => "abcdefghijklmnopqrstuvwxyz234567"[b % 32]).join("");
}
