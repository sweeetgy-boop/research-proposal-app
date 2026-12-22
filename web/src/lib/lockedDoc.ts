/** 잠긴 문서(ADR 0108) — 서버가 409 `code: doc_locked` 로 답한 것. 더 새 버전에서 만든 문서라
 *  지금 버전의 앱이 열면 그 문서에 걸린 확인 절차·저장 규칙을 지킬 수 없다. */
import { isApiError } from "@/api/client";

export const LOCKED_CODE = "doc_locked";
export const LOCKED_TITLE = "잠긴 문서입니다";
/** 서버 문구가 오지 않았을 때만 쓴다(서버의 `domain/rules/doc_lock.LOCKED_MESSAGE` 와 같은 글) */
export const LOCKED_NOTE = "이 문서는 지금 버전에서 열 수 없습니다 — 더 새 버전에서 만든 문서입니다. 관리자에게 알려 주십시오.";

/** 잠긴 문서인가 — 과제 응답의 문서 줄(`DocRef.locked`) */
export const isLockedDoc = (doc: { locked?: boolean }): boolean => doc.locked === true;

/** 열 수 있는 문서만 — 기능의 패널·고르기 목록(자가 점검 대상·자료 고르기·공유 …)은 이것으로 잠긴 문서를 뺀다.
 *  잠긴 문서는 서버가 읽기·고치기·자료로 쓰이기를 모두 막으므로 고를 수 있게 두면 누른 뒤에야 안내가 나온다. */
export function openDocs<T extends { locked?: boolean }>(docs: readonly T[] | null | undefined): T[] {
  return (docs ?? []).filter((d) => !isLockedDoc(d));
}

/** 잠긴 문서라서 난 오류인가 — 그렇다면 서버가 준 안내 문구, 아니면 null */
export function lockedDetail(error: unknown): string | null {
  if (!isApiError(error) || error.problem.code !== LOCKED_CODE) return null;
  return error.problem.detail?.trim() || LOCKED_NOTE;
}
