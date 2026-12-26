/** 제안서 "예상 연구비(안)" API (ADR 0115) — `/v1/budget…`. 응답 모양은 서버 `entrypoints/api/ext/budget.py`·
 *  `domain/rules/budget_estimate.py` 와 같다. 계산은 서버 도메인 규칙이 한다 — 화면은 입력 모양만 만든다.
 *  금액 단위는 모두 천원. 빈 칸은 모르는 값이다(0 이 아니다). 글은 사용자가 넣은 글이라 글자로만 그린다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";
import type { ReferenceView } from "./reference";
import type { BudgetHelp } from "./suggestApi";

const V = "/v1";
const enc = encodeURIComponent;

export type Row = Record<string, string | undefined>;
export interface BudgetInput {
  months: string;
  internal: Row[];
  external: Row[];
  equipment: Row[];
  activity: Record<string, Row>;
  commissioned: Row[];
  indirect: Row[];
  none: string[];
  single_year: boolean | null;
}
export type ListName = "internal" | "external" | "equipment" | "commissioned" | "indirect";

export interface Problem { field: string; message: string }
export interface EstimateResult {
  months: number | null;
  internal_amounts: (number | null)[];
  external_amounts: (number | null)[];
  equipment_amounts: (number | null)[];
  lines: { key: string; title: string; amount: number | null; missing: string[] }[];
  net_total: { key: string; title: string; amount: number | null; missing: string[] };
  indirect_cap: number | null;
  indirect_over: boolean;
  indirect_rate_percent: number;
  problems: Problem[];
  warnings: string[];
}

export interface AmountView { title: string; amount: number | null; text: string; missing: string[] }
export interface SummaryLine {
  key: string;
  title: string;
  group: string;
  kind: "item" | "subtotal" | "total";
  amount: number | null;
  text: string;
  missing: string[];
  /** "미지급"(내부인건비) 또는 빈 값 */
  note: string;
}
export interface Summary {
  lines: SummaryLine[];
  net: AmountView;
  gross: AmountView;
  indirect_cap: { amount: number | null; text: string; rate_percent: number; over: boolean; label: string };
  unpaid_note: string;
  warnings: string[];
  problems: Problem[];
}

export type BodyBasis = "net" | "gross" | "none";
/** 본문 "소요예산(추정액)"에 금액이 실제로 들어가 있는가 */
export interface BodyState {
  basis: BodyBasis;
  basis_label: string;
  wanted: number | null;
  wanted_text: string;
  current: number | null;
  current_text: string;
  current_account: string;
  state: "matched" | "differs" | "unknown" | "manual" | "no_run";
  message: string;
}
export interface BodySync { applied: boolean; changed: boolean; message: string; note: string }

export interface BudgetView {
  doc_id: string;
  version: number;
  title: string;
  name: string;
  appendix_name: string;
  /** 공유받은 사람의 응답에는 과제·제안서·본문 기준·예산과목·별첨 여부가 없다(서버 허용 목록, ADR 0125) */
  project_id?: string | null;
  /** 이 산출내역의 제안서 번호 — 주소를 만드는 데만 쓴다(화면에 글자로 보이지 않는다) */
  run_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  input: BudgetInput;
  result: EstimateResult;
  summary: Summary;
  body_basis?: BodyBasis;
  account?: string;
  attach?: boolean;
  /** 별첨 표로 만들 수 없는 까닭 — 만들 수 있으면(또는 아직 비었으면) 빈 값 */
  appendix_problem?: string;
  body?: BodyState | null;
  /** 유사과제 연구비 참고 — 찾은 적이 없으면 null (ADR 0118, `reference.ts`) */
  reference?: ReferenceView | null;
}

/** 지금 마무리하면 별첨이 붙는가 (ADR 0117) */
export interface AppendixState {
  will_attach: boolean;
  state: "ready" | "off" | "empty" | "refused";
  message: string;
}

export interface BudgetBrief {
  doc_id: string;
  version: number;
  title: string;
  updated_at: string;
  net: AmountView;
  gross: AmountView;
  body_basis: BodyBasis;
  attach: boolean;
  appendix: AppendixState;
  body: BodyState;
}

/** 그 제안서의 산출내역이 잠겨 있다(ADR 0108) — 제목과 안내만, 새로 만들 수 없다 */
export interface LockedEstimate { doc_id: string; title: string; lock_message: string }
export interface RunBudget { budget: BudgetBrief | null; locked?: LockedEstimate }

export interface CategoryConfig {
  key: string;
  /** 입력 묶음 이름(internal·external·equipment·activity·commissioned·indirect) */
  input: string;
  group: string;
  name: string;
  formula_text: string;
  basis: string;
  rule: string;
  unpaid: boolean;
  /** "미지급" 또는 빈 값 */
  badge: string;
}
export interface BudgetConfig {
  name: string;
  appendix_name: string;
  unit: string;
  basis_line: string;
  basis: { name: string; document: string; article: string; revised: string; revised_label: string }[];
  checked_on: string;
  indirect_rate_percent: number;
  max_rows: number;
  categories: CategoryConfig[];
  activity_rows: { key: string; name: string }[];
  body_bases: { key: BodyBasis; label: string }[];
  unpaid_note: string;
  /** 산출근거 작성 도움말 (ADR 0119) — 설정에 없으면 null */
  help?: BudgetHelp | null;
  /** AI 품목·산출근거 제안을 쓰는가 — 설정에서 껐으면 false */
  suggest?: boolean;
}

export interface SaveBody {
  base_version: number;
  budget: BudgetInput;
  body_basis: BodyBasis;
  account: string;
  attach: boolean;
}

export const getConfig = () => request<{ config: BudgetConfig }>(`${V}/budget/config`);
export const openForRun = (runId: string) =>
  request<{ budget: BudgetView; created: boolean }>(`${V}/budget`, { method: "POST", body: { run_id: runId } });
export const getBudget = (docId: string) => request<{ budget: BudgetView }>(`${V}/budget/${enc(docId)}`);
export const getRunBudget = (runId: string) => request<RunBudget>(`${V}/budget/runs/${enc(runId)}`);
export const computeBudget = (docId: string, budget: BudgetInput, signal?: AbortSignal) =>
  request<{ result: EstimateResult; summary: Summary; appendix_problem: string }>(`${V}/budget/${enc(docId)}/compute`, {
    method: "POST",
    body: { budget },
    ...(signal ? { signal } : {}),
  });
export const saveBudget = (docId: string, body: SaveBody) =>
  request<{ budget: BudgetView; saved: boolean; body_sync: BodySync }>(`${V}/budget/${enc(docId)}`, { method: "PUT", body });
/** 별첨으로 붙일지만 바꾼다 — 표와 본문 금액은 그대로 */
export const setAttach = (docId: string, body: { base_version: number; attach: boolean }) =>
  request<{ budget: BudgetBrief }>(`${V}/budget/${enc(docId)}/attach`, { method: "PUT", body });

export const budgetKeys = {
  config: ["budget", "config"] as const,
  doc: (id: string) => ["budget", "doc", id] as const,
  run: (runId: string) => ["budget", "run", runId] as const,
};

export function useBudgetConfig() {
  return useQuery({ queryKey: budgetKeys.config, queryFn: getConfig, staleTime: 10 * 60_000 });
}

export function useBudget(docId: string) {
  return useQuery({ queryKey: budgetKeys.doc(docId), queryFn: () => getBudget(docId), enabled: docId !== "" });
}

/** 그 제안서의 산출내역 요약 — 없으면 null (과제 폴더 패널·제안서 마무리 화면이 쓴다) */
export function useRunBudget(runId: string | null) {
  return useQuery({ queryKey: budgetKeys.run(runId ?? ""), queryFn: () => getRunBudget(runId ?? ""), enabled: !!runId });
}

export function useOpenForRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (runId: string) => openForRun(runId),
    onSuccess: (out) => {
      qc.setQueryData(budgetKeys.doc(out.budget.doc_id), { budget: out.budget });
      if (out.budget.run_id) void qc.invalidateQueries({ queryKey: budgetKeys.run(out.budget.run_id) });
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

export function useSaveBudget(docId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: SaveBody) => saveBudget(docId, body),
    // 다른 창에서 먼저 저장했다(409) — 지금 저장된 것을 읽어 온다(화면의 고침은 그대로 둔다)
    onError: () => void qc.invalidateQueries({ queryKey: budgetKeys.doc(docId) }),
    onSuccess: async (out) => {
      // 저장보다 먼저 떠난 읽기가 늦게 와서 새 값을 옛 값으로 덮지 않게
      await qc.cancelQueries({ queryKey: budgetKeys.doc(docId) });
      qc.setQueryData(budgetKeys.doc(docId), { budget: out.budget });
      if (out.budget.run_id) {
        void qc.invalidateQueries({ queryKey: budgetKeys.run(out.budget.run_id) });
        // 제안서 쪽 화면(입력·마무리)이 본문 금액을 새로 읽게 한다
        void qc.invalidateQueries({ queryKey: keys.run(out.budget.run_id) });
      }
      void qc.invalidateQueries({ queryKey: projectKeys.all });
    },
  });
}

/** ⑥ 마무리 화면의 [별첨으로 붙이기] 켬·끔 */
export function useSetAttach(runId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ doc_id, ...body }: { doc_id: string; base_version: number; attach: boolean }) => setAttach(doc_id, body),
    onSuccess: (out) => {
      qc.setQueryData(budgetKeys.run(runId), { budget: out.budget });
      // 편집기는 처음 읽은 값으로 시작한다 — 옛 켬·끔 값이 남아 되돌아가지 않게 캐시를 버린다
      qc.removeQueries({ queryKey: budgetKeys.doc(out.budget.doc_id) });
      // "렌더 전 점검" 칸의 "별첨 n건이 붙습니다"를 새로 읽게 한다
      void qc.invalidateQueries({ queryKey: keys.renderCheck(runId) });
    },
    // 다른 창에서 먼저 저장했다(409) — 지금 값을 다시 읽어 온다
    onError: () => void qc.invalidateQueries({ queryKey: budgetKeys.run(runId) }),
  });
}
