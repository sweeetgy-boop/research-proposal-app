/** 문서 다듬기 API (ADR 0099) — `/v1/refine…`. 글은 사용자·AI 글이라 글자로만 그린다(HTML 로 넣지 않는다). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { projectKeys } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";

const V = "/v1/refine";
const enc = encodeURIComponent;

export interface RefineProblem {
  kind: "missing" | "grounds" | "format";
  kind_label: string;
  text: string;
  sentence: number | null;
  excerpt: string;
}

export interface RefineItem {
  key: string;
  title: string;
  group: string;
  kind: "text" | "paragraphs" | "choice";
  multiple: boolean;
  required: boolean;
  options: { key: string; label: string }[];
  original: string | string[];
  original_shown: string | string[];
  problems: RefineProblem[];
  guide: string;
  /** AI 에 보낸 항목인가 */
  asked: boolean;
  /** 검증을 지난 AI 초안 — 없으면 null */
  draft: string | string[] | null;
  draft_dropped: number;
  decision: "accept" | "keep" | "edit" | null;
  final: string | string[];
  final_shown: string | string[];
}

export interface RefineCounts {
  missing?: number;
  grounds?: number;
  format?: number;
  drafted?: number;
  accepted?: number;
  edited?: number;
  kept?: number;
  dropped?: number;
}

export interface RefineBrief {
  doc_id: string;
  kind: string;
  kind_label: string;
  title: string;
  status: string;
  version: number;
  updated_at: string;
  project: { id: string; title: string } | null;
  counts: RefineCounts;
}

export interface RefineView {
  doc: RefineBrief;
  items: RefineItem[];
  required: {
    label: string;
    status: string;
    status_label: string;
    empty_titles: string[];
  }[];
  counts: RefineCounts;
  not_found: string[];
  truncated: boolean;
  draft: {
    status: "ok" | "failed" | "skipped";
    reason: string;
    dropped: number;
    asked: number;
    made_at: string;
  } | null;
  render_mode: "template" | "generate" | string;
}

export const listRefined = () => request<{ docs: RefineBrief[] }>(V);
export const getRefined = (id: string) =>
  request<RefineView>(`${V}/${enc(id)}`);
export const uploadRefine = (file: Blob, projectId?: string) =>
  request<RefineView>(
    `${V}/files${projectId ? `?project_id=${enc(projectId)}` : ""}`,
    {
      method: "POST",
      rawBody: file,
    },
  );
/** AI 호출 — signal 로 끊으면 서버도 그 작업을 멈춘다(cancel_on_disconnect, 499) */
export const draftRefine = (id: string, signal?: AbortSignal) =>
  request<RefineView>(`${V}/${enc(id)}/ai/draft`, {
    method: "POST",
    ...(signal ? { signal } : {}),
  });
export const decideRefine = (
  id: string,
  baseVersion: number,
  decisions: Record<string, unknown>,
) =>
  request<RefineView>(`${V}/${enc(id)}/decisions`, {
    method: "PUT",
    body: { base_version: baseVersion, decisions },
  });

/** 한글 파일 — 최종 글(받아들인 것·직접 고친 것·나머지는 원문)만 든다 */
export async function downloadRefined(
  id: string,
): Promise<{ blob: Blob; filename: string }> {
  const res = await rawRequest(`${V}/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return {
    blob,
    filename: filenameFromDisposition(
      res.headers.get("content-disposition"),
      "refined-proposal.hwpx",
    ),
  };
}

export const refineKeys = {
  all: ["refine"] as const,
  doc: (id: string) => ["refine", "doc", id] as const,
};

export function useRefinedList() {
  return useQuery({
    queryKey: refineKeys.all,
    queryFn: listRefined,
    staleTime: 0,
    refetchOnMount: "always",
  });
}

export function useRefined(id: string) {
  return useQuery({
    queryKey: refineKeys.doc(id),
    queryFn: () => getRefined(id),
    enabled: id !== "",
  });
}

function useAfterWrite() {
  const qc = useQueryClient();
  return (view: RefineView) => {
    qc.setQueryData(refineKeys.doc(view.doc.doc_id), view);
    void qc.invalidateQueries({ queryKey: refineKeys.all });
    if (view.doc.project)
      void qc.invalidateQueries({
        queryKey: projectKeys.one(view.doc.project.id),
      });
  };
}

export function useUploadRefine() {
  const after = useAfterWrite();
  return useMutation({
    mutationFn: ({ file, projectId }: { file: Blob; projectId?: string }) =>
      uploadRefine(file, projectId),
    onSuccess: after,
  });
}

/** AI 보완 초안 — 응답 시간 제한 없이 기다리고 경과 초와 [취소]를 준다(`useAiCall`·`AiWaiting`, ADR 0038) */
export function useDraftRefine(id: string) {
  const after = useAfterWrite();
  return useAiCall(async (_: void, signal: AbortSignal) => {
    const out = await draftRefine(id, signal);
    after(out);
    return out;
  });
}

export function useDecide(id: string) {
  const after = useAfterWrite();
  return useMutation({
    mutationFn: ({
      baseVersion,
      decisions,
    }: {
      baseVersion: number;
      decisions: Record<string, unknown>;
    }) => decideRefine(id, baseVersion, decisions),
    onSuccess: after,
  });
}
