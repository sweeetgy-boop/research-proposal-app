/** 특허 문서 3종 API (ADR 0104) — `/v1/patents…` + 공용 문서 저장 `PUT /v1/docs/{id}`.
 *  응답 글은 사용자·AI·수집 자료의 글(비신뢰) — 글자로만 그린다. 응답에는 내부 문서 번호가 없다(선행 특허는
 *  출원번호·명칭·출원인 기관·요지·자료원·링크). 모든 문서는 "변리사 검토용 초안"(`banner`). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type PatentKind = "prior_art" | "invention_disclosure" | "patent_spec";
export interface AiState {
  ok: boolean;
  called: boolean;
  notice: string | null;
}
export interface SourceInfo {
  origin: "run" | "plan";
  label: string;
  title: string;
}
export interface PriorPatentRow {
  ref: string;
  no: number;
  number: string;
  title: string;
  applicant: string;
  gist: string;
  year: number | null;
  source_label: string;
  url: string | null;
  common: string;
  difference: string;
  no_comparison: boolean;
}
export interface PriorArtView {
  source: SourceInfo;
  summary: string[];
  search: {
    searched_at: string;
    /** 공유받은 사람의 응답에는 검색 기록·버린 수·AI 상태·점검 결과가 없다(서버 허용 목록, ADR 0125) */
    query_text?: string;
    keywords?: string[];
    found?: number;
    live_label?: string;
    live?: { label: string; count: number; status_label: string }[];
  };
  patents: PriorPatentRow[];
  notices?: string[];
  dropped?: number;
  dropped_notice?: string | null;
  ai?: AiState;
}
export interface DisclosureItem {
  key: string;
  title: string;
  kind: "text" | "paragraphs" | "blank";
  who: "ai" | "app" | "human" | "blank";
  group: string;
  editable?: boolean;
  value: string | string[];
  hint?: string | null;
}
export interface DisclosureView {
  source: SourceInfo;
  form_note: string;
  blank_note: string;
  items: DisclosureItem[];
  dropped?: number;
  dropped_notice?: string | null;
  ai?: AiState;
}
export interface RefSign {
  sign: string;
  name: string;
}
export interface ClaimOut {
  n: number;
  kind: "independent" | "dependent";
  refers: number | null;
  text: string;
  line: string;
}
export interface TermIssue {
  code: string;
  label: string;
  message: string;
  sign: string;
  name: string;
  values: string[];
  where: string[];
}
export interface CheckView {
  ok: boolean;
  total: number;
  counts: { code: string; label: string; count: number }[];
  issues: TermIssue[];
  checked_at: string;
}
export interface SpecView {
  source: SourceInfo;
  drawings_note: string;
  sections: { key: string; title: string; lines: string[] }[];
  reference_signs: RefSign[];
  claims: ClaimOut[];
  independent: number;
  check?: CheckView;
  dropped?: number;
  dropped_notice?: string | null;
  ai?: AiState;
}
export interface PatentDoc {
  doc_id: string;
  kind: PatentKind;
  kind_label: string;
  step: 1 | 2 | 3;
  version: number;
  title: string;
  project_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  banner: string;
  next_kind?: PatentKind | null;
  next_label?: string | null;
  chain?: Record<PatentKind, string | null>;
  prior_art?: PriorArtView;
  disclosure?: DisclosureView;
  spec?: SpecView;
}
export interface PatentRow {
  doc_id: string;
  kind: PatentKind;
  kind_label: string;
  step: number;
  title: string;
  project_title: string;
  version: number;
  project_id: string | null;
  updated_at: string;
}
export interface PriorArtIn {
  run_id?: string;
  plan_doc_id?: string;
  project_id?: string | null;
}
/** 명세서 저장·점검 몸통 */
export interface SpecDraftIn {
  sections: Record<string, string[]>;
  reference_signs: RefSign[];
  claims: { kind: "independent" | "dependent"; refers: number | null; text: string }[];
}

export const patentKeys = {
  all: [...keys.runs, "patents"] as const,
  one: (id: string) => [...keys.runs, "patent", id] as const,
};

export const listPatents = (projectId?: string) =>
  request<{ docs: PatentRow[]; banner: string }>(`${V}/patents${projectId ? `?project_id=${enc(projectId)}` : ""}`);
export const getPatent = (id: string) => request<{ patent: PatentDoc }>(`${V}/patents/${enc(id)}`);
/** 선행기술 조사 — 이때만 검색·AI 를 부른다. 시간 제한 없음(취소는 signal) */
export const makePriorArt = (body: PriorArtIn, signal?: AbortSignal) =>
  request<{ patent: PatentDoc }>(`${V}/patents/ai/prior-art`, { method: "POST", body, signal });
/** 다음 문서(조사서 → 신고서, 신고서 → 명세서) — AI */
export const makeNext = (id: string, next: "disclosure" | "spec", signal?: AbortSignal) =>
  request<{ patent: PatentDoc }>(`${V}/patents/${enc(id)}/ai/${next}`, { method: "POST", signal });
/** 도면 부호·용어 점검 — AI 없음, 저장하지 않음. draft 가 있으면 그 글을 본다 */
export const checkSpec = (id: string, draft?: SpecDraftIn) =>
  request<{ check: CheckView }>(`${V}/patents/${enc(id)}/check`, { method: "POST", ...(draft ? { body: draft } : {}) });
/** 공용 문서 저장 — 서버 저장 규칙이 사람이 고칠 수 있는 칸만 받는다 */
export const saveContent = (id: string, baseVersion: number, content: Record<string, unknown>) =>
  request<{ saved: boolean }>(`${V}/docs/${enc(id)}`, { method: "PUT", body: { base_version: baseVersion, content } });

export interface HwpxFile {
  blob: Blob;
  filename: string;
}
export async function downloadHwpx(id: string): Promise<HwpxFile> {
  const res = await rawRequest(`${V}/patents/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return { blob, filename: filenameFromDisposition(res.headers.get("content-disposition"), "patent-draft.hwpx") };
}

const FRESH = { staleTime: 0, refetchOnMount: "always" } as const;

export function usePatents() {
  return useQuery({ queryKey: patentKeys.all, queryFn: () => listPatents(), ...FRESH });
}

export function usePatent(id: string) {
  return useQuery({ queryKey: patentKeys.one(id), queryFn: () => getPatent(id), enabled: id !== "", ...FRESH });
}

/** 만들기·저장 뒤 — 이 문서·목록·과제 폴더를 새로 읽는다 */
export function usePatentStored() {
  const qc = useQueryClient();
  return (doc: { doc_id: string; project_id?: string | null }, fresh?: PatentDoc) => {
    if (fresh) qc.setQueryData(patentKeys.one(doc.doc_id), { patent: fresh });
    else void qc.invalidateQueries({ queryKey: patentKeys.one(doc.doc_id) });
    void qc.invalidateQueries({ queryKey: patentKeys.all });
    if (doc.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(doc.project_id) });
  };
}
