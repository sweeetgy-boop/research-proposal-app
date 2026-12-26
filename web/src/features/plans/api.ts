/** 연구계획서·평가 기준 자가 점검 API (ADR 0095) — `/v1/plans…` + 공용 문서 경로 `/v1/docs/{id}`.
 *  응답 모양은 서버 `domain/models/plans.py` 와 같다. 글은 사용자·AI·수집 자료 글이라 글자로만 그린다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { projectKeys } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";

const V = "/v1";
const enc = encodeURIComponent;

export type TableRow = Record<string, string>;
export type FormValues = Record<string, unknown>;

export interface LaborRow { kind?: string; name?: string; series?: string; rank?: string; base?: string; rate?: string; note?: string }
export interface AmountRow { [key: string]: string | undefined; amount?: string }
export interface BudgetInput {
  months: string;
  internal: LaborRow[];
  external: AmountRow[];
  equipment: AmountRow[];
  activity: Record<string, { basis?: string; amount?: string; note?: string }>;
  commissioned: AmountRow[];
  indirect: AmountRow[];
  none: string[];
  single_year: boolean | null;
}

export interface BudgetLine { key: string; title: string; amount: number | null; missing: string[] }
export interface BudgetResult {
  months: number | null;
  months_source: "input" | "project" | "none";
  internal_amounts: (number | null)[];
  lines: BudgetLine[];
  indirect_cap: number | null;
  indirect_over: boolean;
  single_year: boolean;
  problems: { field: string; message: string }[];
  warnings: string[];
  proposal_budget: string;
  /** "1차년도(2027년) 기준" — 금액이 어느 해의 것인가 */
  year_note: string;
}

export interface GoalHint { year: string; draft: string; hint: string }
export interface PlanInfo {
  proposal_title: string;
  proposal_budget: string;
  overlap_status: "checked" | "failed" | "skipped";
  overlap_summary: string;
  overlap_reading: string;
  overlap_rows: { doc_id: string; title: string; source_label: string; blocking: boolean; similar: boolean }[];
  goal_hints: GoalHint[];
  ai: { status?: string; reason?: string; dropped?: number };
  notices: string[];
  drafted: string[];
  carried: string[];
  /** 과제의 착수일·완료예정일에서 앱이 채운 칸(연구기간) — 옛 문서에는 없다 */
  from_project?: string[];
}

export interface EvalRow {
  key: string;
  label: string;
  points: number;
  score: number | null;
  reason: string;
  basis: string[];
  basis_titles: string[];
  advice: string[];
  empty: boolean;
}
export interface SelfEval {
  plan_title: string;
  rows: EvalRow[];
  reference_total: number | null;
  scored: number;
  max_total: number;
  selection_note: string;
  ai: { status?: string; reason?: string; dropped?: number };
  notices: string[];
}

export interface PlanDocOut {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  version: number;
  form_id: string | null;
  form_name: string | null;
  /** 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  project?: { id: string; title: string } | null;
  shared?: boolean;
  content: {
    values?: FormValues;
    budget?: BudgetInput;
    budget_result?: BudgetResult;
    plan?: PlanInfo;
    eval?: SelfEval;
    source?: { doc_id?: string; run_id?: string };
    [extra: string]: unknown;
  };
  updated_at: string;
}

export interface FormSectionOut {
  key: string;
  title: string;
  kind: "text" | "paragraphs" | "table" | "choice" | "blank";
  required: boolean;
  group: string;
  columns?: { key: string; title: string }[];
  rows?: { key: string; title: string }[];
  options?: { key: string; title: string }[];
  multiple?: boolean;
}
export interface FormOut { id: string; name: string; sections: FormSectionOut[] }

export interface PlanBrief {
  doc_id: string;
  kind: string;
  kind_label: string;
  title: string;
  version: number;
  updated_at: string;
  project: { id: string; title: string } | null;
}

export const fromProposal = (body: { run_id: string; project_id?: string }, signal?: AbortSignal) =>
  request<{ doc: PlanBrief; plan: PlanInfo; budget_result: BudgetResult }>(
    `${V}/plans/ai/from-proposal`,
    { method: "POST", body, ...(signal ? { signal } : {}) },
  );
export const computeBudget = (docId: string, budget: BudgetInput) =>
  request<{ result: BudgetResult; values: FormValues }>(`${V}/plans/${enc(docId)}/budget`, {
    method: "POST",
    body: { budget },
  });
export const startSelfEval = (docId: string, signal?: AbortSignal) =>
  request<{ doc: PlanBrief; eval: SelfEval }>(`${V}/plans/${enc(docId)}/ai/self-eval`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
export const getDoc = (id: string) => request<{ doc: PlanDocOut }>(`${V}/docs/${enc(id)}`);
export const saveDoc = (id: string, baseVersion: number, content: PlanDocOut["content"]) =>
  request<{ doc: PlanDocOut; saved: boolean }>(`${V}/docs/${enc(id)}`, {
    method: "PUT",
    body: { base_version: baseVersion, content },
  });
export const listForms = () => request<{ forms: FormOut[] }>(`${V}/forms`);

export async function downloadHwpx(id: string): Promise<{ blob: Blob; filename: string }> {
  const res = await rawRequest(`${V}/docs/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return {
    blob,
    filename: filenameFromDisposition(res.headers.get("content-disposition"), "research-plan.hwpx"),
  };
}

export const planKeys = {
  doc: (id: string) => ["plans", "doc", id] as const,
  forms: ["plans", "forms"] as const,
};

export function usePlanDoc(id: string) {
  return useQuery({ queryKey: planKeys.doc(id), queryFn: () => getDoc(id), enabled: id !== "" });
}

export function useForms() {
  return useQuery({ queryKey: planKeys.forms, queryFn: listForms, staleTime: 5 * 60_000 });
}

function useAfterWrite() {
  const qc = useQueryClient();
  return (projectId?: string | null) => {
    void qc.invalidateQueries({ queryKey: projectKeys.all });
    if (projectId) void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
  };
}

/** AI 이어 쓰기 — 시간 제한 없이 기다리고 경과 초와 [취소](ADR 0038) */
export function useFromProposal() {
  const after = useAfterWrite();
  return useAiCall(async (body: { run_id: string; project_id?: string }, signal: AbortSignal) => {
    const out = await fromProposal(body, signal);
    after(out.doc.project?.id);
    return out;
  });
}

export function useStartSelfEval() {
  const after = useAfterWrite();
  return useAiCall(async (docId: string, signal: AbortSignal) => {
    const out = await startSelfEval(docId, signal);
    after(out.doc.project?.id);
    return out;
  });
}

export function useComputeBudget(docId: string) {
  return useMutation({ mutationFn: (budget: BudgetInput) => computeBudget(docId, budget) });
}

export function useSaveDoc(id: string) {
  const qc = useQueryClient();
  const after = useAfterWrite();
  return useMutation({
    mutationFn: ({ baseVersion, content }: { baseVersion: number; content: PlanDocOut["content"] }) =>
      saveDoc(id, baseVersion, content),
    onSuccess: (out) => {
      qc.setQueryData(planKeys.doc(id), { doc: out.doc });
      after(out.doc.project?.id);
    },
  });
}
