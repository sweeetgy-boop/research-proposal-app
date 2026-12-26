/** 연구동향보고서 API (ADR 0100) — `/v1/trends…`. 응답 글은 사용자·AI·수집 자료의 글(비신뢰) — 글자로만 그린다.
 *  응답에는 내부 문서 번호가 없다(출처는 번호·제목·기관·연도·자료원·링크). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type SectionKey = "summary" | "domestic" | "foreign" | "patents" | "own" | "implications";
export type SectionStatus = "ok" | "no_material" | "no_grounded" | "ai_failed";

export interface TrendSentence {
  text: string;
  /** 출처 번호 — 출처 목록의 n */
  sources: number[];
}
export interface TrendSource {
  n: number;
  title: string;
  by: string;
  year: number | null;
  source_label: string;
  url: string | null;
  category_label: string;
}
export interface TrendSection {
  key: SectionKey;
  title: string;
  part: string;
  status: SectionStatus;
  status_label: string | null;
  /** 공유받은 사람의 응답에는 없다(서버 허용 목록, ADR 0125) */
  found?: number;
  sentences: TrendSentence[];
  /** AI 가 실패했을 때만 — 찾은 자료의 목록(서술 없음) */
  materials: TrendSource[];
}
export interface TrendPart {
  key: string;
  title: string;
  sections: SectionKey[];
}
export interface TrendReport {
  doc_id: string;
  version: number;
  title: string;
  topic: string;
  keywords: string[];
  /** 공유받은 사람의 응답에는 과제·고침 표시·검색 기록·버린 수·AI 상태가 없다(서버 허용 목록, ADR 0125) */
  project_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  edited?: boolean;
  /** "요청한 시점(…)에 찾은 자료로 만든 초안입니다." */
  notice: string;
  searched_at: string;
  search?: {
    queries: string[];
    found: { label: string; count: number }[];
    live_label: string;
    live: { label: string; count: number; status_label: string }[];
  };
  dropped?: number;
  dropped_notice?: string | null;
  ai?: { ok: boolean; called: boolean; notice: string | null };
  parts: TrendPart[];
  sections: TrendSection[];
  sources: TrendSource[];
}
export interface TrendRow {
  doc_id: string;
  title: string;
  topic: string;
  version: number;
  project_id: string | null;
  updated_at: string;
  searched_at: string;
  sources: number;
  ai_ok: boolean;
}
export interface ReportIn {
  topic: string;
  keywords?: string[];
  project_id?: string | null;
}
export interface SectionEdit {
  key: SectionKey;
  sentences: TrendSentence[];
}

export const trendKeys = {
  all: [...keys.runs, "trends"] as const,
  one: (id: string) => [...keys.runs, "trend", id] as const,
};

export const listReports = () => request<{ reports: TrendRow[] }>(`${V}/trends`);
export const getReport = (id: string) => request<{ report: TrendReport }>(`${V}/trends/${enc(id)}`);
/** 새 보고서 — 이때만 검색·AI 를 부른다. 시간 제한 없음(취소는 signal) */
export const makeReport = (body: ReportIn, signal?: AbortSignal) =>
  request<{ report: TrendReport }>(`${V}/trends/ai/report`, { method: "POST", body, signal });
export const refreshReport = (id: string, baseVersion: number, signal?: AbortSignal) =>
  request<{ report: TrendReport; saved: boolean }>(`${V}/trends/${enc(id)}/ai/refresh`, {
    method: "POST",
    body: { base_version: baseVersion },
    signal,
  });
export const saveReport = (id: string, baseVersion: number, sections: SectionEdit[]) =>
  request<{ report: TrendReport; saved: boolean }>(`${V}/trends/${enc(id)}`, {
    method: "PUT",
    body: { base_version: baseVersion, sections },
  });

export interface HwpxFile {
  blob: Blob;
  filename: string;
}
export async function downloadHwpx(id: string): Promise<HwpxFile> {
  const res = await rawRequest(`${V}/trends/${enc(id)}/hwpx`);
  const blob = await res.blob();
  return { blob, filename: filenameFromDisposition(res.headers.get("content-disposition"), "trend-report.hwpx") };
}

const FRESH = { staleTime: 0, refetchOnMount: "always" } as const;

export function useReports() {
  return useQuery({ queryKey: trendKeys.all, queryFn: listReports, ...FRESH });
}

export function useReport(id: string) {
  return useQuery({ queryKey: trendKeys.one(id), queryFn: () => getReport(id), enabled: id !== "", ...FRESH });
}

/** 저장·다시 만들기 뒤 — 이 보고서·목록·과제 폴더를 새로 읽는다 */
export function useReportStored() {
  const qc = useQueryClient();
  return (report: TrendReport) => {
    qc.setQueryData(trendKeys.one(report.doc_id), { report });
    void qc.invalidateQueries({ queryKey: trendKeys.all });
    if (report.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(report.project_id) });
  };
}
