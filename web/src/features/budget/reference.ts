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
  /** 상한을 넘어 싣지 않은 다른 값 */
  others_hidden: number;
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
  found: boolean;
  message: string;
}

export const findReference = (docId: string, signal: AbortSignal) =>
  request<ReferenceResult>(`/v1/budget/${encodeURIComponent(docId)}/ai/reference`, { method: "POST", signal });

/** 찾은 결과로 온 문서와 화면이 들고 있는 문서 가운데 새 버전. 찾는 동안 다른 저장이 있었어도 편집기가 자기 화면 값의 버전
 *  (`base`)을 따로 들고 있어 다른 창의 고침을 덮지 않는다. */
export function mergeReference(held: BudgetView | undefined, out: ReferenceResult): BudgetView {
  return held && held.version > out.budget.version ? held : out.budget;
}

export function foundOn(iso: string): string {
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? "" : at.toLocaleDateString("ko-KR");
}
