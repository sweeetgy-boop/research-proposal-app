/** ④ 에서 고치던 글 — 서버가 맡지 못한 채 화면이 내려가면(로그인이 풀림, 고르지 않은 글이 남음) 여기 두었다가, 같은 사람이 그 화면을
 *  다시 열면 이어 준다. 이 창의 기억에만 둔다: 다른 계정이 로그인하면 창을 새로 열어 함께 사라진다 (ADR 0142·0143). 남아 있으면
 *  창을 닫을 때 붙잡는다. */
import type { Mine } from "./moveEdits";

export interface KeptEdit { mine: Mine; /** 이 창이 서버에 둔 임시 저장의 표식 */ mark?: string }
const kept = new Map<string, KeptEdit>();
const warn = (e: BeforeUnloadEvent) => e.preventDefault();

export function keepEdit(runId: string, edit: KeptEdit): void {
  kept.set(runId, edit);
  window.addEventListener("beforeunload", warn);
}
/** 꺼내면 비운다 */
export function takeEdit(runId: string): KeptEdit | null {
  const edit = kept.get(runId) ?? null;
  kept.delete(runId);
  if (kept.size === 0) window.removeEventListener("beforeunload", warn);
  return edit;
}
