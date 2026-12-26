/** 보고회 발표자료 API (ADR 0105) — `/v1/slides…`. 응답 모양은 서버 `entrypoints/api/ext/slides.slides_view` 와 같다.
 *  글은 문서·AI·사용자 글이라 글자로만 그린다. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { projectKeys } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";
import type { MeetingKind } from "./model";

const V = "/v1";
const enc = encodeURIComponent;

export interface BulletOut {
  text: string;
  origin: "ai" | "doc" | "user";
  origin_label: string;
}
export interface SlideTableOut {
  title: string;
  columns: string[];
  rows: string[][];
  truncated: boolean;
}
export interface SlideOut {
  key: string;
  number: number;
  title: string;
  bullets: BulletOut[];
  basis: { source_label: string; title: string }[];
  placeholder: string;
  needs_results?: boolean;
  extra: boolean;
  table: SlideTableOut | null;
}
export interface SlidesView {
  doc_id: string;
  version: number;
  title: string;
  name: string;
  /** 공유받은 사람의 응답에는 과제·버린 수·AI 상태·고치기 상한이 없다(서버 허용 목록, ADR 0125) */
  project_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  meeting: MeetingKind;
  meeting_label: string;
  cover: { title: string; subtitle: string };
  notice: string;
  order_note: string;
  basis_note: string;
  presenter: { label: string; value: string }[];
  slides: SlideOut[];
  sources: { label: string; title?: string }[];
  placeholders?: number;
  dropped?: number;
  dropped_notice?: string | null;
  ai?: { ok: boolean; called: boolean; notice: string | null };
  limits?: { bullets: number; chars: number };
}

export const draftSlides = (body: { project_id: string; kind: MeetingKind }, signal?: AbortSignal) =>
  request<{ slides: SlidesView }>(`${V}/slides/ai/draft`, { method: "POST", body, ...(signal ? { signal } : {}) });
export const getSlides = (id: string) => request<{ slides: SlidesView }>(`${V}/slides/${enc(id)}`);
export const saveSlides = (id: string, baseVersion: number, slides: { key: string; bullets: string[] }[]) =>
  request<{ slides: SlidesView; saved: boolean }>(`${V}/slides/${enc(id)}`, {
    method: "PUT",
    body: { base_version: baseVersion, slides },
  });

export async function downloadPptx(id: string): Promise<{ blob: Blob; filename: string }> {
  const res = await rawRequest(`${V}/slides/${enc(id)}/pptx`);
  const blob = await res.blob();
  return { blob, filename: filenameFromDisposition(res.headers.get("content-disposition"), "slides.pptx") };
}

export const slidesKeys = { one: (id: string) => ["slides", id] as const };

export function useSlides(id: string) {
  return useQuery({ queryKey: slidesKeys.one(id), queryFn: () => getSlides(id), enabled: id !== "" });
}

function useAfterWrite() {
  const qc = useQueryClient();
  return (projectId?: string | null) => {
    void qc.invalidateQueries({ queryKey: projectKeys.all });
    if (projectId) void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
  };
}

/** AI 초안 — 시간 제한 없이 기다리고 경과 초와 [취소](ADR 0038) */
export function useDraftSlides() {
  const after = useAfterWrite();
  return useAiCall(async (body: { project_id: string; kind: MeetingKind }, signal: AbortSignal) => {
    const out = await draftSlides(body, signal);
    after(out.slides.project_id);
    return out;
  });
}

export function useSaveSlides(id: string) {
  const qc = useQueryClient();
  const after = useAfterWrite();
  return useMutation({
    mutationFn: (args: { baseVersion: number; slides: { key: string; bullets: string[] }[] }) =>
      saveSlides(id, args.baseVersion, args.slides),
    onSuccess: (out) => {
      qc.setQueryData(slidesKeys.one(id), { slides: out.slides });
      after(out.slides.project_id);
    },
  });
}
