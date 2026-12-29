/** 파일을 내려받은 뒤 부르는 신호 — 물을지(문서마다 한 번·문서 주인·묻는 종류)는 서버가 정한다.
 *  부르는 쪽은 기다리지 않는다(내려받기가 먼저). 물음 상자가 아직 그려지지 않았으면 신호를 남겨 둔다. */
export interface RatingTarget {
  /** run = 제안서, doc = 작업 문서 */
  source: "run" | "doc";
  id: string;
}

const waiting: RatingTarget[] = [];
let listener: (() => void) | null = null;

export function askRating(target: RatingTarget): void {
  if (!waiting.some((t) => t.source === target.source && t.id === target.id)) waiting.push(target);
  listener?.();
}

export function takeRating(): RatingTarget | undefined {
  return waiting.shift();
}

/** 세션이 바뀌면 앞사람의 문서를 묻지 않는다 */
export function dropRatings(): void {
  waiting.length = 0;
}

export function onAskRating(fn: () => void): () => void {
  listener = fn;
  return () => {
    if (listener === fn) listener = null;
  };
}
