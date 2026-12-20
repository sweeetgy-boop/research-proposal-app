/** 성과 홍보문 API (ADR 0106) — `/v1/promo…`. 응답 글은 수집 자료·AI·사용자의 글(비신뢰) — 글자로만 그린다.
 *  고르기 목록의 `ref` 는 다시 보낼 때만 쓰고 화면에 그 번호를 그리지 않는다. 초안 응답에는 저장소 문서 번호가 없다. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type PromoKind = "press" | "news" | "video";

/** 고르기 목록의 한 줄 — 과제명·연도·부서·연구책임자 표기(요약문에 적힌 그대로) */
export interface PromoSourceRow {
  title: string;
  year: number | null;
  department: string;
  pi: string;
  project_type: string;
  /** 다시 보낼 때만 — 화면에 그리지 않는다 */
  ref: { doc_id: string; title: string; source: string; source_label: string; url: string | null };
}
export interface PressDraft {
  title: string;
  subtitle: string;
  body: string[];
  /** 문의처 — 늘 빈칸(담당자가 한글 파일에서 적는다) */
  contact: string;
}
export interface NewsDraft {
  title: string;
  body: string[];
}
export interface VideoScene {
  scene: string;
  caption: string;
  narration: string;
}
export interface VideoDraft {
  scenes: VideoScene[];
}
export interface Promo {
  doc_id: string;
  version: number;
  title: string;
  project_id: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  edited: boolean;
  /** "초안 — 홍보 담당 확인 전 배포하지 마십시오" */
  notice: string;
  source: { title: string; year: number | null; department: string; line: string };
  kinds: { key: PromoKind; label: string }[];
  press: PressDraft | null;
  news: NewsDraft | null;
  video: VideoDraft | null;
  dropped: number;
  dropped_notice: string | null;
  ai: { ok: boolean; called: boolean; notice: string | null };
}
export interface PromoRow {
  doc_id: string;
  title: string;
  source_title: string;
  source_year: number | null;
  kinds: string[];
  version: number;
  project_id: string | null;
  updated_at: string;
}
export interface DraftIn {
  source_ref: { doc_id: string };
  kinds: PromoKind[];
  project_id?: string | null;
}
export interface PromoEdit {
  press?: Omit<PressDraft, "contact">;
  news?: NewsDraft;
  video?: VideoDraft;
}

export const promoKeys = {
  all: [...keys.runs, "promo"] as const,
  sources: (q: string) => [...keys.runs, "promo-sources", q] as const,
  one: (id: string) => [...keys.runs, "promo-doc", id] as const,
};

export const listPromos = () => request<{ promos: PromoRow[] }>(`${V}/promo`);
export const searchSources = (q: string) => request<{ sources: PromoSourceRow[] }>(`${V}/promo/sources?q=${enc(q)}`);
export const getPromo = (id: string) => request<{ promo: Promo }>(`${V}/promo/${enc(id)}`);
/** 새 초안 — 이때만 AI 를 부른다. 시간 제한 없음(취소는 signal) */
export const makeDraft = (body: DraftIn, signal?: AbortSignal) =>
  request<{ promo: Promo }>(`${V}/promo/ai/draft`, { method: "POST", body, signal });
export const redraft = (id: string, baseVersion: number, signal?: AbortSignal) =>
  request<{ promo: Promo; saved: boolean }>(`${V}/promo/${enc(id)}/ai/redraft`, {
    method: "POST",
    body: { base_version: baseVersion },
    signal,
  });
export const savePromo = (id: string, baseVersion: number, edit: PromoEdit) =>
  request<{ promo: Promo; saved: boolean }>(`${V}/promo/${enc(id)}`, {
    method: "PUT",
    body: { base_version: baseVersion, ...edit },
  });

export interface HwpxFile {
  blob: Blob;
  filename: string;
}
export async function downloadHwpx(id: string): Promise<HwpxFile> {
  const res = await rawRequest(`${V}/promo/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return { blob, filename: filenameFromDisposition(res.headers.get("content-disposition"), "promo.hwpx") };
}

const FRESH = { staleTime: 0, refetchOnMount: "always" } as const;

export function usePromos() {
  return useQuery({ queryKey: promoKeys.all, queryFn: listPromos, ...FRESH });
}

/** 고르기 목록 — 검색어는 [찾기]를 누를 때만 바뀐다(치는 동안 묻지 않는다) */
export function useSources(q: string) {
  return useQuery({ queryKey: promoKeys.sources(q), queryFn: () => searchSources(q), enabled: q !== "" });
}

export function usePromo(id: string) {
  return useQuery({ queryKey: promoKeys.one(id), queryFn: () => getPromo(id), enabled: id !== "", ...FRESH });
}

/** 저장·다시 만들기 뒤 — 이 초안·목록·과제 폴더를 새로 읽는다 */
export function usePromoStored() {
  const qc = useQueryClient();
  return (promo: Promo) => {
    qc.setQueryData(promoKeys.one(promo.doc_id), { promo });
    void qc.invalidateQueries({ queryKey: promoKeys.all });
    if (promo.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(promo.project_id) });
  };
}
