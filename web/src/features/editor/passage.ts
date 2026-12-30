/** 고른 문단 — AI 고치기(`RewritePanel`)가 쓴다. `desk.passage()` 가 지금 커서(또는 선택)가 있는 문단들을 돌려준다.
 *  번호는 서버가 지금 아는 것이라 그대로 `/v1/editor/{ref}/ai/…` 로 보낼 수 있다. */
import type { TextBlock } from "./api";
import type { RewriteParagraph } from "./rewriteApi";

export interface Passage {
  cell: string;
  title: string;
  /** 고른 부분이 걸친 문단 전체 */
  blocks: TextBlock[];
  /** 고른 글자만 (커서만 있으면 빈 글) */
  selected: string;
}

/** 문단 하나를 바꿔 넣기 */
export interface Replacement {
  /** AI 에게 보낸 문단 — 편집기의 지금 글이 이것과 한 글자라도(굵게까지) 다르면 바꾸지 않는다 */
  sent: RewriteParagraph;
  /** 그 자리에 들어갈 문단들 — 첫 문단이 원래 번호를, 나머지는 `from` 으로 근거를 잇는다 */
  blocks: readonly RewriteParagraph[];
}
