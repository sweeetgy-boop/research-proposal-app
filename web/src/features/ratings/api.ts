/** 한 줄 평가 API (ADR 0131) — 문서 번호는 본문으로만 보낸다(주소에 남지 않게). */
import { useQuery } from "@tanstack/react-query";
import { request } from "@/api/client";
import { useSessionEpoch } from "@/features/notifications/sessionTag";
import type { RatingTarget } from "./ask";

export interface RatingChoice {
  key: string;
  label: string;
}

export interface RatingPrompt {
  ask: true;
  kind_label: string;
  question: string;
  choices: RatingChoice[];
  hours_label: string;
  max_hours: number;
}

export interface RatingSummary {
  question: string;
  hours_label: string;
  choices: RatingChoice[];
  /** 답이 적은 종류에 수 대신 보이는 글 */
  few_label: string;
  /** 몇 건 단위로 갱신되는지 */
  update_note: string;
  rows: { kind: string; label: string; counts: Record<string, number> | null; total: number | null; average_hours: number | null }[];
}

export const claimPrompt = (target: RatingTarget) => request<RatingPrompt | { ask: false }>("/v1/ratings/ask", { method: "POST", body: target });

/** choice null = 건너뛰기 */
export const sendAnswer = (target: RatingTarget, choice: string | null, hours: number | null) =>
  request<{ ok: true }>("/v1/ratings/answer", { method: "POST", body: { ...target, choice, hours } });

export function useRatingSummary() {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: ["ratings", "admin", epoch], queryFn: () => request<RatingSummary>("/v1/admin/ratings"), staleTime: 30_000, retry: false });
}
