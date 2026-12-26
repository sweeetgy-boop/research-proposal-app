/** 예상 성과 추천 API (ADR 0097·0122) — `/v1/outcomes…`. 응답 글은 사용자·AI·수집 자료의 글(비신뢰) — 글자로만 그린다.
 *  응답에는 내부 문서 번호가 없다(비슷한 기존 건은 제목·기관·연도·자료원·링크). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";
import { planKeys } from "@/features/plans/api";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

/** 성과 종류 key — 특허·논문과 서버 설정(`config/outcomes.yaml kinds`)의 다른 종류. 화면은 이름(label)만 보인다 */
export type Branch = string;
export type ResearchField = "management" | "technology";

export interface SimilarRef {
  /** 공유받은 사람의 응답에는 없다 */
  ref?: string;
  title: string;
  by: string;
  year: number | null;
  source_label: string;
  url: string | null;
}
export interface OutcomeCandidate {
  id: string;
  title: string;
  /** 과제의 어느 항목에서 나왔는지 */
  basis: { key?: string; title: string }[];
  /** 과제의 그 구절 — 확인되지 않았으면 빈 글. 공유받은 사람의 응답에는 없다 */
  quote?: string;
  /** 쓸 부서 — 입력에 있을 때만, 없으면 빈 글 */
  department: string;
  target: string;
  /** 비슷한 기존 건·차이점은 특허·논문만 — 다른 종류는 빈 목록·빈 글 */
  similar: SimilarRef[];
  no_similar: boolean;
  /** 비슷한 기존 건과의 차이점 — 없으면 "확인된 유사 건 없음" */
  difference: string;
  chosen: boolean;
}
export interface OutcomeBranch {
  key: Branch;
  label: string;
  /** 근거 조항·서식 항목 — 없으면 빈 글 */
  rule: string;
  /** AI 의 답을 받지 못한 종류 — "추천 없음"이 아니다 */
  failed?: boolean;
  /** 남은 추천이 없을 때 "추천할 예상 성과가 없습니다(근거 부족)" */
  notice?: string | null;
  candidates: OutcomeCandidate[];
}
export interface FieldGuess {
  field: ResearchField;
  label: string;
  why: string;
}
/** 과제의 분야 — value 는 사용자가 확인한 값, guess 는 앱의 짐작(제안으로만) */
export interface OutcomesField {
  value: ResearchField | null;
  label: string | null;
  guess: FieldGuess | null;
  options: { key: ResearchField; label: string }[];
}
export interface OutcomesView {
  doc_id: string;
  version: number;
  title: string;
  name: string;
  /** 공유받은 사람의 응답에는 과제·검색 기록·분야·버린 수·AI 상태·넣은 기록이 없다(서버 허용 목록, ADR 0125) */
  project_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  source: { origin: "run" | "plan" | "idea"; label: string; title: string };
  notice: string;
  searched_at?: string;
  search?: {
    keywords: string[];
    found: { key: Branch; label: string; count: number }[];
    live_label: string;
    live: { label: string; count: number; status_label: string }[];
  };
  branches: OutcomeBranch[];
  chosen: string[];
  /** 특허·논문만 받은 옛 문서의 안내 */
  others_notice?: string | null;
  /** 과제에 속하지 않거나 공유받은 문서면 null */
  field?: OutcomesField | null;
  dropped?: number;
  dropped_notice?: string | null;
  ai?: { ok: boolean; called: boolean; notice: string | null };
  applied?: { plan_doc_id: string; count: number; at: string }[];
}
export interface OutcomesRow {
  doc_id: string;
  title: string;
  version: number;
  project_id: string | null;
  origin: "run" | "plan" | "idea";
  /** 받은 글의 과제명(가제) */
  source_title: string;
  updated_at: string;
  candidates: number;
  chosen: number;
}

export interface SuggestBody {
  run_id?: string;
  plan_doc_id?: string;
  idea?: Record<string, unknown>;
  project_id?: string;
}

export const suggestOutcomes = (body: SuggestBody, signal?: AbortSignal) =>
  request<{ outcomes: OutcomesView }>(`${V}/outcomes/ai/suggest`, { method: "POST", body, ...(signal ? { signal } : {}) });
export const getOutcomes = (id: string) => request<{ outcomes: OutcomesView }>(`${V}/outcomes/${enc(id)}`);
export const listOutcomes = (projectId?: string | null) =>
  request<{ docs: OutcomesRow[] }>(`${V}/outcomes${projectId ? `?project_id=${enc(projectId)}` : ""}`);
export const saveChoices = (id: string, baseVersion: number, chosen: string[]) =>
  request<{ outcomes: OutcomesView; saved: boolean }>(`${V}/outcomes/${enc(id)}/choices`, {
    method: "PUT",
    body: { base_version: baseVersion, chosen },
  });
export const applyToPlan = (id: string, planDocId: string, baseVersion: number, again = false) =>
  request<{ outcomes: OutcomesView; plan: { doc_id: string; version: number; project_id: string | null }; added: number; held_notice?: string | null }>(
    `${V}/outcomes/${enc(id)}/apply`,
    { method: "POST", body: { plan_doc_id: planDocId, base_version: baseVersion, again } },
  );

/** 실용화 계획 체크를 제안·저장할 문서 — 내 제안서 또는 내 연구계획서(그 버전) */
export type CheckTarget = { run_id: string } | { plan_doc_id: string; base_version: number };
export interface ChecksView {
  target: "proposal" | "plan";
  version: number;
  rows: { key: string; label: string; because: string[]; checked: boolean }[];
  /** 전에 고른 성과로 체크했는데 지금 고른 것과는 이어지지 않는 항목의 안내 — 체크는 그대로 */
  left_notice: string | null;
  blocked: string | null;
  body_blocked: string | null;
  /** 넣기를 누르면 들어갈 줄 수 */
  to_add: number;
  /** 전에 넣은 성과인데 그 줄이 지금 글에 없다는 안내 — 없으면 null */
  held_notice?: string | null;
}
const targetQuery = (t: CheckTarget) => ("run_id" in t ? `run_id=${enc(t.run_id)}` : `plan_doc_id=${enc(t.plan_doc_id)}`);
export const getChecks = (id: string, t: CheckTarget) => request<{ checks: ChecksView }>(`${V}/outcomes/${enc(id)}/checks?${targetQuery(t)}`);
export const saveChecks = (id: string, t: CheckTarget, keys: string[]) =>
  request<{ checks: ChecksView; outcomes: OutcomesView; added: number }>(`${V}/outcomes/${enc(id)}/checks`, { method: "POST", body: { ...t, keys } });
export const applyToProposal = (id: string, runId: string, baseVersion: number, again = false) =>
  request<{ version: number; added: number; over: { title: string; chars: number; limit: number }[] }>(`${V}/outcomes/${enc(id)}/apply-proposal`, {
    method: "POST",
    body: { run_id: runId, base_version: baseVersion, again },
  });
export const projectOfRun = (runId: string) => request<{ project: { id: string } }>(`${V}/runs/${enc(runId)}/project`);

/** 과제의 분야를 확인한다 — null 이면 확인을 지운다 */
export const saveField = (projectId: string, field: ResearchField | null) =>
  request<{ field: ResearchField | null; field_label: string | null }>(`${V}/outcomes/projects/${enc(projectId)}/field`, {
    method: "PUT",
    body: { field },
  });

export const outcomeKeys = {
  all: ["outcomes"] as const,
  one: (id: string) => ["outcomes", "doc", id] as const,
  checks: (id: string) => ["outcomes", "checks", id] as const,
  project: (runId: string) => ["outcomes", "project", runId] as const,
  list: (projectId: string | null | undefined) => ["outcomes", "list", projectId ?? ""] as const,
};

export function useOutcomes(id: string | null | undefined) {
  return useQuery({ queryKey: outcomeKeys.one(id ?? ""), queryFn: () => getOutcomes(id ?? ""), enabled: !!id });
}

export function useChecks(id: string, target: CheckTarget) {
  return useQuery({ queryKey: [...outcomeKeys.checks(id), target], queryFn: () => getChecks(id, target) });
}

/** 체크·본문을 저장한 뒤 — 그 제안서(또는 계획서)의 모든 화면과 제안을 새로 읽게 한다 */
export function useAfterChecks(id: string, target: CheckTarget) {
  const qc = useQueryClient();
  const after = useAfterOutcomes();
  return async (view?: OutcomesView) => {
    if (view) after(view);
    await Promise.all([
      qc.invalidateQueries({ queryKey: outcomeKeys.checks(id) }),
      qc.invalidateQueries({ queryKey: "run_id" in target ? keys.run(target.run_id) : planKeys.doc(target.plan_doc_id) }),
    ]);
  };
}

export function useOutcomeList(projectId: string | null | undefined, enabled = true) {
  return useQuery({ queryKey: outcomeKeys.list(projectId), queryFn: () => listOutcomes(projectId), enabled });
}

/** 받은·고친 뒤 — 이 문서·목록·과제 폴더를 새로 읽게 한다 */
export function useAfterOutcomes() {
  const qc = useQueryClient();
  return (view: OutcomesView) => {
    qc.setQueryData(outcomeKeys.one(view.doc_id), { outcomes: view });
    void qc.invalidateQueries({ queryKey: ["outcomes", "list"] });
    void qc.invalidateQueries({ queryKey: outcomeKeys.checks(view.doc_id) }); // 고른 것이 바뀌면 체크 제안도 바뀐다
    if (view.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(view.project_id) });
  };
}

/** 분야를 확인한 뒤 — 그 과제의 모든 예상 성과(안)의 순서와 과제 폴더를 새로 읽게 한다 */
export function useAfterField() {
  const qc = useQueryClient();
  return async (projectId: string) => {
    void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
    await qc.invalidateQueries({ queryKey: ["outcomes", "doc"] });
  };
}
