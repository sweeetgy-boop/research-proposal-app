/** 보고서 중간·완료 API — 공용 문서 경로만 쓴다. 문서 글은 사용자 글(비신뢰) — 글자로만 그린다. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { request } from "@/api/client";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type ReportPhase = "interim" | "final";
export const PHASES: { key: ReportPhase; label: string }[] = [
  { key: "interim", label: "중간 보고서" },
  { key: "final", label: "완료 보고서" },
];
export const REPORT_FORM = "bylaw_annex06";

export interface ReportDoc {
  id: string;
  version: number;
  title: string;
  content: { report_phase?: ReportPhase; [key: string]: unknown };
}

export const reportKeys = {
  one: (id: string) => [...keys.runs, "report-doc", id] as const,
};

export const getReport = (id: string) => request<{ doc: ReportDoc }>(`${V}/docs/${enc(id)}`);
export const createReport = (projectId: string, title: string, phase: ReportPhase) =>
  request<{ doc: ReportDoc }>(`${V}/projects/${enc(projectId)}/docs`, {
    method: "POST",
    body: {
      kind: "report",
      form_id: REPORT_FORM,
      title,
      content: { report_phase: phase },
    },
  });
/** 고른 값만 바꾼다 — 내용은 지금 그대로 보낸다(공용 경로는 내용을 통째로 받는다) */
export const savePhase = (doc: ReportDoc, phase: ReportPhase) =>
  request<{ doc: ReportDoc; saved: boolean }>(`${V}/docs/${enc(doc.id)}`, {
    method: "PUT",
    body: {
      base_version: doc.version,
      content: { ...doc.content, report_phase: phase },
    },
  });

export function useReport(id: string) {
  return useQuery({
    queryKey: reportKeys.one(id),
    queryFn: () => getReport(id),
    staleTime: 0,
  });
}

export function useReportStored(projectId: string) {
  const qc = useQueryClient();
  return (doc?: ReportDoc) => {
    if (doc) qc.setQueryData(reportKeys.one(doc.id), { doc });
    void qc.invalidateQueries({ queryKey: projectKeys.one(projectId) });
  };
}
