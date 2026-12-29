/** 고른 문단 — AI 고치기(KE-C)가 쓸 자리. `desk.passage()` 가 지금 커서(또는 선택)가 있는 문단들을 돌려준다.
 *  번호는 서버가 지금 아는 것이라 그대로 `/v1/editor/{ref}/ai/…` 로 보낼 수 있다. 이 PR 에는 부르는 곳이 없다. */
import type { TextBlock } from "./api";

export interface Passage {
  cell: string;
  title: string;
  /** 고른 부분이 걸친 문단 전체 */
  blocks: TextBlock[];
  /** 고른 글자만 (커서만 있으면 빈 글) */
  selected: string;
}
