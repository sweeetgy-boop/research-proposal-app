/** 유사과제 연구비 참고 API (ADR 0118) — `POST /v1/budget/{doc_id}/ai/reference`. 문구·통계는 서버 규칙
 *  (`domain/rules/budget_reference.py`)이 만든다. 금액 칸을 채우는 값이 아니라 읽을거리다. */
import { request } from "@/api/client";
import type { BudgetView } from "./api";

export interface ReferenceValue {
  /** 비신뢰 글 — 글자로만 그린다 */
  title: string;
  year: number | null;
  kind: string;
  /** 천원. 값을 확인해야 하면 null */
  amount: number | null;
  amount_text: string;
  /** 원문에 적힌 연구비 글자(공시 요약문) */
  budget_text: string;
  status: string;
  check: boolean;
}
export interface ReferenceItem extends ReferenceValue {
  similar: boolean;
  similar_label: string;
  /** 같은 과제의 다른 값 — 다른 연도·다른 자료 */
  others: ReferenceValue[];
}
export interface ReferenceView {
  found_at: string;
  headline: string;
  stats: { count: number; min: number; max: number; median: number } | null;
  notes: string[];
  cautions: string[];
  items: ReferenceItem[];
}
export interface ReferenceResult {
  budget: BudgetView;
  /** 결과를 얹은 문서 버전 */
  based_on: number;
  found: boolean;
  message: string;
}

export const findReference = (docId: string, signal: AbortSignal) =>
  request<ReferenceResult>(`/v1/budget/${encodeURIComponent(docId)}/ai/reference`, { method: "POST", signal });

/** 찾은 결과를 화면이 들고 있는 문서에 얹는다. 그 사이 다른 창에서 저장했으면(버전이 다르다) 참고만 바꾸고 버전은 그대로 둔다 —
 *  버전까지 올리면 다음 [저장]이 충돌 안내 없이 다른 창의 고침을 덮는다. */
export function mergeReference(held: BudgetView | undefined, out: ReferenceResult): BudgetView {
  if (!held || held.version === out.based_on) return out.budget;
  return { ...held, reference: out.budget.reference };
}

export function foundOn(iso: string): string {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? "" : at.toLocaleDateString("ko-KR");
}
