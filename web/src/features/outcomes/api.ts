/** 예상 성과 추천 API (ADR 0097) — `/v1/outcomes…`. 응답 글은 사용자·AI·수집 자료의 글(비신뢰) — 글자로만 그린다.
 *  응답에는 내부 문서 번호가 없다(비슷한 기존 건은 제목·기관·연도·자료원·링크). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type Branch = "patent" | "paper";

export interface SimilarRef {
  ref: string;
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
  basis: { key: string; title: string }[];
  similar: SimilarRef[];
  no_similar: boolean;
  /** 비슷한 기존 건과의 차이점 — 없으면 "확인된 유사 건 없음" */
  difference: string;
  chosen: boolean;
}
export interface OutcomeBranch {
  key: Branch;
  label: string;
  /** 남은 추천이 없을 때 "추천할 예상 성과가 없습니다(근거 부족)" */
  notice: string | null;
  candidates: OutcomeCandidate[];
}
export interface OutcomesView {
  doc_id: string;
  version: number;
  title: string;
  name: string;
  project_id: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  source: { origin: "run" | "plan" | "idea"; label: string; title: string };
  notice: string;
  searched_at: string;
  search: {
    keywords: string[];
    found: { key: Branch; label: string; count: number }[];
    live_label: string;
    live: { label: string; count: number; status_label: string }[];
  };
  branches: OutcomeBranch[];
  chosen: string[];
  dropped: number;
  dropped_notice: string | null;
  ai: { ok: boolean; called: boolean; notice: string | null };
  applied: { plan_doc_id: string; count: number; at: string }[];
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
export const applyToPlan = (id: string, planDocId: string, baseVersion: number) =>
  request<{ outcomes: OutcomesView; plan: { doc_id: string; version: number; project_id: string | null }; added: number }>(
    `${V}/outcomes/${enc(id)}/apply`,
    { method: "POST", body: { plan_doc_id: planDocId, base_version: baseVersion } },
  );

export const outcomeKeys = {
  all: ["outcomes"] as const,
  one: (id: string) => ["outcomes", "doc", id] as const,
  list: (projectId: string | null | undefined) => ["outcomes", "list", projectId ?? ""] as const,
};

export function useOutcomes(id: string | null | undefined) {
  return useQuery({ queryKey: outcomeKeys.one(id ?? ""), queryFn: () => getOutcomes(id ?? ""), enabled: !!id });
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
    if (view.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(view.project_id) });
  };
}
