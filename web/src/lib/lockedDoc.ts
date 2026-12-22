/** 잠긴 문서(ADR 0108) — 서버가 409 `code: doc_locked` 로 답한 것. 더 새 버전에서 만든 문서라
 *  지금 버전의 앱이 열면 그 문서에 걸린 확인 절차·저장 규칙을 지킬 수 없다. */
import { isApiError } from "@/api/client";

export const LOCKED_CODE = "doc_locked";
export const LOCKED_TITLE = "잠긴 문서입니다";
/** 서버 문구가 오지 않았을 때만 쓴다(서버의 `domain/rules/doc_lock.LOCKED_MESSAGE` 와 같은 글) */
export const LOCKED_NOTE = "이 문서는 지금 버전에서 열 수 없습니다 — 더 새 버전에서 만든 문서입니다. 관리자에게 알려 주십시오.";

/** 잠긴 문서라서 난 오류인가 — 그렇다면 서버가 준 안내 문구, 아니면 null */
export function lockedDetail(error: unknown): string | null {
  if (!isApiError(error) || error.problem.code !== LOCKED_CODE) return null;
  return error.problem.detail?.trim() || LOCKED_NOTE;
}
