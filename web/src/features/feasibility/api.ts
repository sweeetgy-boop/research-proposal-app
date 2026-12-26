/** 제안서 검토(타당성 검토서·제출 전 자가 점검) API (ADR 0094) — `/v1/feasibility…` + 공용 문서 경로 `/v1/docs/{id}`.
 *  응답 모양은 서버 `domain/models/feasibility.py` 와 같다. 글은 사용자·AI·수집 자료 글이라 글자로만 그린다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { projectKeys } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";

const V = "/v1";
const enc = encodeURIComponent;

/** met·partly·not_met·unknown = AI 참고 판단, needs_check·partial_overlap·no_overlap = '중복 여부'(엔진 결과로만) */
export type Verdict = "met" | "partly" | "not_met" | "unknown" | "needs_check" | "partial_overlap" | "no_overlap";
export type Grade = "A" | "B" | "C";

export interface Opinion {
  text: string;
  basis: string[];
  /** 근거가 된 중복성 표의 행 — 화면은 표의 제목으로 바꿔 보인다(내부 번호를 보이지 않는다). 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  rows?: string[];
}

export interface CriterionRow {
  key: "scope" | "overlap" | "method" | "practical";
  label: string;
  verdict: Verdict;
  verdict_label: string;
  reason: string;
  basis: string[];
  basis_titles: string[];
  /** 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  rows?: string[];
}

export interface RequiredCheck {
  key: string;
  label: string;
  status: "filled" | "partial" | "missing";
  status_label: string;
  items: string[];
  empty: string[];
  empty_titles: string[];
}

export interface OverlapRow {
  doc_id: string;
  title: string;
  source: string;
  source_label: string;
  url: string | null;
  tier: string;
  similarity: number;
  rerank_score: number | null;
  blocking: boolean;
  judgment: string | null;
  judgment_label: string;
  similar: boolean;
  status: string | null;
  keywords: string[];
}

/** 검토서·자가 점검이 함께 쓰는 내용 — 등급 칸 없음 */
export interface ReviewBody {
  origin: "run" | "upload";
  proposal_title: string;
  proposal: Record<string, unknown>;
  proposal_not_found: string[];
  criteria: CriterionRow[];
  required: RequiredCheck[];
  /** 다른 과제의 표 — 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  overlap?: OverlapRow[];
  overlap_status?: "checked" | "failed" | "skipped";
  necessity: Opinion[];
  rd_cost: Opinion[];
  advice: Opinion[];
  /** 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  ai?: { status: "ok" | "failed" | "skipped"; reason: string; dropped: number };
  notices?: string[];
}

/** 타당성 검토서 — 참고 등급 제안이 더 있다(화면에만, 한글 파일의 확정 칸은 빈칸) */
export interface FeasibilityReview extends ReviewBody {
  suggested_grade: Grade | null;
  grade_reason: string;
  grade_basis: string[];
}

export interface FeasDocBrief {
  doc_id: string;
  kind: "feasibility_review" | "self_check" | string;
  kind_label: string;
  title: string;
  status: string;
  version: number;
  updated_at: string;
  project: { id: string; title: string } | null;
  /** 올린 파일로 만든 검토서는 AI 검토 전에는 false */
  reviewed: boolean;
  origin: "run" | "upload" | null;
}

export interface FoundItem {
  key: string;
  title: string;
  text: string;
}

export interface UploadOut {
  doc: FeasDocBrief;
  found: FoundItem[];
  not_found: string[];
  /** 확인 필요 — 제목은 찾았는데 값 꼴이 맞지 않아 그 칸만 비운 항목(표시가 둘 이상 등) */
  unclear?: { key: string; title: string; reason: string }[];
  truncated: boolean;
}

export type FormValues = Record<string, string | string[]>;

export interface WorkDocOut {
  id: string;
  kind: string;
  kind_label: string;
  title: string;
  status: string;
  version: number;
  form_id: string | null;
  form_name: string | null;
  /** 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  project?: { id: string; title: string } | null;
  content: {
    values?: FormValues;
    review?: FeasibilityReview | null;
    check?: ReviewBody;
    upload?: { values: Record<string, unknown>; not_found: string[] };
    source?: { origin?: string; run_id?: string };
    [extra: string]: unknown;
  };
  files: string[];
  shared: boolean;
  updated_at: string;
}

export interface FormSectionOut {
  key: string;
  title: string;
  kind: "text" | "paragraphs" | "table" | "choice" | "blank";
  required: boolean;
  group: string;
  options: { key: string; title: string }[];
}

export interface FormOut {
  id: string;
  number: string;
  name: string;
  sections: FormSectionOut[];
}

export const listReviews = () =>
  request<{ docs: FeasDocBrief[] }>(`${V}/feasibility`);
export interface ReviewStart {
  run_id?: string;
  upload_doc_id?: string;
  project_id?: string;
}
/** AI 호출 — signal 로 끊으면 서버도 그 작업을 멈춘다(cancel_on_disconnect, 499) */
export const startReview = (body: ReviewStart, signal?: AbortSignal) =>
  request<{ doc: FeasDocBrief; review: FeasibilityReview }>(
    `${V}/feasibility/ai/review`,
    { method: "POST", body, ...(signal ? { signal } : {}) },
  );
export const startSelfCheck = (runId: string, signal?: AbortSignal) =>
  request<{ doc: FeasDocBrief; check: ReviewBody }>(
    `${V}/feasibility/ai/self-check`,
    { method: "POST", body: { run_id: runId }, ...(signal ? { signal } : {}) },
  );
export const uploadProposal = (file: Blob, projectId?: string) =>
  request<UploadOut>(
    `${V}/feasibility/files${projectId ? `?project_id=${enc(projectId)}` : ""}`,
    { method: "POST", rawBody: file },
  );
export const getDoc = (id: string) =>
  request<{ doc: WorkDocOut }>(`${V}/docs/${enc(id)}`);
export const saveDoc = (
  id: string,
  baseVersion: number,
  content: WorkDocOut["content"],
) =>
  request<{ doc: WorkDocOut; saved: boolean }>(`${V}/docs/${enc(id)}`, {
    method: "PUT",
    body: { base_version: baseVersion, content },
  });
export const listForms = () => request<{ forms: FormOut[] }>(`${V}/forms`);

/** 한글 파일 — 서식 칸 값만 든다(참고 등급·4개 기준 표는 화면에만) */
export async function downloadHwpx(
  id: string,
): Promise<{ blob: Blob; filename: string }> {
  const res = await rawRequest(`${V}/docs/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return {
    blob,
    filename: filenameFromDisposition(
      res.headers.get("content-disposition"),
      "feasibility-review.hwpx",
    ),
  };
}

export const feasKeys = {
  all: ["feasibility"] as const,
  doc: (id: string) => ["feasibility", "doc", id] as const,
  forms: ["feasibility", "forms"] as const,
};

export function useReviews() {
  return useQuery({
    queryKey: feasKeys.all,
    queryFn: listReviews,
    staleTime: 0,
    refetchOnMount: "always",
  });
}

export function useFeasDoc(id: string) {
  return useQuery({
    queryKey: feasKeys.doc(id),
    queryFn: () => getDoc(id),
    enabled: id !== "",
  });
}

export function useForms() {
  return useQuery({
    queryKey: feasKeys.forms,
    queryFn: listForms,
    staleTime: 5 * 60_000,
  });
}

/** 문서를 만들거나 고친 뒤 — 내 검토서 목록·과제 폴더를 새로 읽는다 */
function useAfterWrite() {
  const qc = useQueryClient();
  return (projectId?: string | null) => {
    void qc.invalidateQueries({ queryKey: feasKeys.all });
    void qc.invalidateQueries({ queryKey: projectKeys.all });
    if (projectId)
      void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
  };
}

/** AI 검토 — 응답 시간 제한 없이 기다리고 경과 초와 [취소]를 준다(`useAiCall`·`AiWaiting`, ADR 0038) */
export function useStartReview() {
  const after = useAfterWrite();
  return useAiCall(async (body: ReviewStart, signal: AbortSignal) => {
    const out = await startReview(body, signal);
    after(out.doc.project?.id);
    return out;
  });
}

export function useStartSelfCheck() {
  const after = useAfterWrite();
  return useAiCall(async (runId: string, signal: AbortSignal) => {
    const out = await startSelfCheck(runId, signal);
    after(out.doc.project?.id);
    return out;
  });
}

export function useUpload() {
  const after = useAfterWrite();
  return useMutation({
    mutationFn: ({ file, projectId }: { file: Blob; projectId?: string }) =>
      uploadProposal(file, projectId),
    onSuccess: (out) => after(out.doc.project?.id),
  });
}

export function useSaveDoc(id: string) {
  const qc = useQueryClient();
  const after = useAfterWrite();
  return useMutation({
    mutationFn: ({
      baseVersion,
      content,
    }: {
      baseVersion: number;
      content: WorkDocOut["content"];
    }) => saveDoc(id, baseVersion, content),
    onSuccess: (out) => {
      qc.setQueryData(feasKeys.doc(id), { doc: out.doc });
      after(out.doc.project?.id);
    },
  });
}
