/** [3] Argon 우선 작성 — 작성자·실패 사유 라벨 */
import type { SectionWriter } from "@/api/types";

export const WRITER_REASON_LABELS: Record<string, string> = {
  error: "오류",
  rate_limit: "호출 한도",
  budget: "일일 상한",
  invalid: "형식 오류",
  timeout: "응답 지연",
};

export const writerReasonLabel = (r: string | null | undefined): string | null => (r ? (WRITER_REASON_LABELS[r] ?? r) : null);

/** "로컬 작성" 배지 설명 — title 과 화면 낭독용 문구에 같이 쓴다 */
export function localWriterNote(writer: SectionWriter | undefined): string {
  const reason = writerReasonLabel(writer?.reason);
  return reason ? `이 섹션은 로컬 모델이 작성 (AI 작성 실패: ${reason})` : "이 섹션은 로컬 모델이 작성 (AI 작성 실패)";
}

/** 근거 대조(로컬) 불일치 알림 코드 */
export const LOCAL_EVIDENCE_MISMATCH = "local_evidence_mismatch";
export const LOCAL_EVIDENCE_MISMATCH_LABEL = "근거 대조(로컬) 불일치";

/** ⑤ 최종 검토가 대기 상한을 넘겨 멈췄는가 (서버 review.error = LLMStalled | ReviewStalled, ADR 0089) */
export const REVIEW_STALLED = new Set(["LLMStalled", "ReviewStalled"]);
export const reviewStalled = (error: string | null | undefined, reviewing: boolean): boolean => !reviewing && REVIEW_STALLED.has(error ?? "");
export const REVIEW_STALL_NOTE =
  "AI가 정해진 시간 안에 답하지 않아 한 번 다시 보냈지만 이번에도 답이 없었습니다. [다시 받기]를 누르거나, 검토 없이 ⑥ 마무리로 가셔도 됩니다.";
