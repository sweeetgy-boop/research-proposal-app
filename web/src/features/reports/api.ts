/** 보고서 중간·완료 API — 읽기·고치기는 공용 문서 경로, 한글 파일 올리기만 `/v1/reports`(ADR 0110).
 *  문서 글·올린 파일의 글은 사용자 글(비신뢰) — 글자로만 그린다. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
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
  /** 붙은 서식(앱이 만든 보고서는 늘 별지 제6호) — 서식 없이 붙인 보고서는 없다 */
  form_id?: string | null;
  content: { report_phase?: ReportPhase; [key: string]: unknown };
  /** 올린 파일을 읽은 적이 있으면 `report_upload` 칸이 있다(내용은 `GET /v1/reports/{id}/upload` 로 본다) */
  meta?: { report_upload?: unknown; [key: string]: unknown };
}

export const reportKeys = {
  one: (id: string) => [...keys.runs, "report-doc", id] as const,
  upload: (id: string) => [...keys.runs, "report-upload", id] as const,
  form: [...keys.runs, "report-form"] as const,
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

/** 서식 항목 — `GET /v1/forms` 의 별지 제6호(연구완료 (중간) 보고서). 글 칸(text·paragraphs)과 선택 칸(choice)·표(table).
 *  서명·확정 칸(blank)은 화면에 없다(어떤 값이 와도 서버가 비운다) */
export interface ReportSection {
  key: string;
  title: string;
  kind: string;
  group: string;
  /** 선택 칸 — 여럿 고를 수 있는가 */
  multiple?: boolean;
  /** 선택 칸의 선택지(서식 등록의 글 그대로) */
  options?: { key: string; title: string }[];
  /** 표의 열 */
  columns?: { key: string; title: string }[];
  /** 표의 정해진 행(없으면 줄을 더하고 지우는 표) */
  rows?: { key: string; title: string }[];
}
interface FormsOut {
  forms: { id: string; sections: ReportSection[] }[];
}
const SHOWN_KINDS = ["text", "paragraphs", "choice", "table"];
/** 화면에서 고칠 수 있는 칸 — 선택지 없는 선택 칸·열 없는 표(옛 응답)는 그릴 것이 없어 뺀다 */
export const editable = (s: ReportSection) =>
  SHOWN_KINDS.includes(s.kind) && (s.kind !== "choice" || (s.options?.length ?? 0) > 0) && (s.kind !== "table" || (s.columns?.length ?? 0) > 0);
export const getReportForm = async (): Promise<ReportSection[]> => {
  const out = await request<FormsOut>(`${V}/forms`);
  const form = out.forms.find((f) => f.id === REPORT_FORM);
  return (form?.sections ?? []).filter(editable);
};
export function useReportForm(enabled: boolean) {
  return useQuery({ queryKey: reportKeys.form, queryFn: getReportForm, enabled, staleTime: 60_000 });
}

type Values = Record<string, unknown>;
/** 서버가 "내용 있음"을 보는 칸(`domain/rules/promo_stages.REPORT_FIELDS`) — 시험 표
 *  `tests/fixtures/promo/report_content_fields.json` 과 같아야 한다(reports.test.tsx 가 견준다) */
export const REPORT_CONTENT_KEYS = [
  "background",
  "goal",
  "period",
  "plan_changes",
  "results",
  "outcome_economic",
  "outcome_technical",
  "outcome_other",
  "utilization_plan",
  "dissemination",
  "main_content",
];
/** 홍보문이 쓰는 칸에 글이 하나라도 있는가 — 없으면 홍보문 자료로 쓰이지 않는다(서버와 같은 칸 목록) */
export function hasContent(content: ReportDoc["content"] | undefined): boolean {
  const values = (content?.values ?? {}) as Values;
  return REPORT_CONTENT_KEYS.map((k) => values[k]).some((v) =>
    typeof v === "string" ? v.trim() !== "" : Array.isArray(v) ? v.some((x) => typeof x === "string" && x.trim() !== "") : false,
  );
}
/** 칸 값만 바꾼다(글·선택·표 — `model.valuesFrom` 이 만든 값) — 고른 중간·완료 값은 그대로 보낸다 */
export const saveValues = (doc: ReportDoc, values: Values) =>
  request<{ doc: ReportDoc; saved: boolean }>(`${V}/docs/${enc(doc.id)}`, {
    method: "PUT",
    body: { base_version: doc.version, content: { ...doc.content, values } },
  });
export const EMPTY_REPORT = "내용이 없어 홍보문 자료로 쓰이지 않습니다";

/* ── 한글 파일 올리기 (ADR 0110) — 세칙 별지 제6호서식 HWPX 를 올리면 서버가 칸을 읽어 값으로 넣는다 ── */
export interface UploadItem {
  key: string;
  /** 서식의 칸 이름 */
  title: string;
  /** 못 읽은 까닭·비운 까닭(서버 문구) */
  reason?: string;
}
export interface UploadView {
  read: UploadItem[];
  not_read: UploadItem[];
  too_long: UploadItem[];
  /** 값은 넣었지만 확인할 칸(머리글이 고쳐져 글이 섞였을 수 있다) — 옛 서버 응답에는 없다 */
  check?: UploadItem[];
  counts: { read: number; not_read: number; too_long: number; check?: number };
  /** 고른 종류와 파일의 표시가 다를 때의 알림 한 줄 */
  phase_notice: string | null;
  /** 서버에 양식 원본이 없어 인쇄된 안내 글을 거르지 못했을 때의 알림 한 줄 */
  guide_notice?: string | null;
  truncated: boolean;
}
export interface UploadOut {
  doc: ReportDoc;
  upload: UploadView | null;
  saved: boolean;
}
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
export const TOO_BIG = "파일이 너무 큽니다. 20MB까지 올릴 수 있습니다.";
export const uploadReport = (projectId: string, phase: ReportPhase, file: Blob, signal?: AbortSignal) =>
  request<UploadOut>(`${V}/reports/files?project_id=${enc(projectId)}&phase=${enc(phase)}`, {
    method: "POST",
    rawBody: file,
    ...(signal ? { signal } : {}),
  });
/** 있는 보고서에 다시 올리기 — 값이 파일의 것으로 통째로 바뀐다(화면이 먼저 확인을 받는다) */
export const reuploadReport = (doc: ReportDoc, file: Blob, signal?: AbortSignal) =>
  request<UploadOut>(`${V}/reports/${enc(doc.id)}/files?base_version=${doc.version}`, {
    method: "POST",
    rawBody: file,
    ...(signal ? { signal } : {}),
  });
export const getUpload = (id: string) => request<{ upload: UploadView | null }>(`${V}/reports/${enc(id)}/upload`);
/** 그 보고서에 마지막으로 올린 파일을 읽은 결과 — 올린 적이 있는 보고서만 묻는다 */
export function useUploadResult(doc: ReportDoc | undefined) {
  const has = !!doc?.meta?.report_upload;
  return useQuery({
    queryKey: reportKeys.upload(doc?.id ?? ""),
    queryFn: () => getUpload(doc!.id),
    enabled: has,
    staleTime: 60_000,
  });
}
export function useUploadStored(projectId: string) {
  const qc = useQueryClient();
  const stored = useReportStored(projectId);
  return (out: UploadOut) => {
    qc.setQueryData(reportKeys.upload(out.doc.id), { upload: out.upload });
    stored(out.doc);
  };
}
export const countsLine = (c: UploadView["counts"]) =>
  `읽은 칸 ${c.read}개 · 못 읽은 칸 ${c.not_read}개 · 길어서 비운 칸 ${c.too_long}개` + (c.check ? ` · 확인할 칸 ${c.check}개` : "");
export const CANCELLED = "올리기를 취소했습니다. 이미 올라갔으면 잠시 뒤 목록에 보입니다.";
/** 취소한 뒤 목록을 다시 부르는 때(ms) — 서버가 늦게 만든 문서도 보이게 */
export const LATE_REFRESH_MS = [3000, 8000];
/** 보고서에 적힌 값이 하나라도 있는가(글·선택·표 어느 칸이든) — 다시 올리기 전에 덮어쓰기 확인을 받을지 */
export function hasAnyValue(content: ReportDoc["content"] | undefined): boolean {
  const values = (content?.values ?? {}) as Values;
  return Object.values(values).some((v) => (typeof v === "string" ? v.trim() !== "" : Array.isArray(v) ? v.length > 0 : false));
}
/** 칸별 알림 — 올린 파일에서 못 읽었거나 길어서 비운 칸의 까닭 */
export function uploadMarks(view: UploadView | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const it of [...(view?.not_read ?? []), ...(view?.too_long ?? [])]) out[it.key] = it.reason ?? "";
  return out;
}
/** 칸별 알림 — 값은 들어갔지만 확인할 칸의 까닭(값이 있어도 보인다) */
export function uploadChecks(view: UploadView | null | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const it of view?.check ?? []) out[it.key] = it.reason ?? "";
  return out;
}

/* ── 한글 파일 내려받기 (ADR 0120) — 지금 저장된 버전. 양식 원본이 있는 서버는 원본의 칸을 채우고, 없으면 항목 정리본을 준다 ── */
export type FormMode = "original" | "outline";
export interface ReportFile {
  blob: Blob;
  filename: string;
  /** 원본 채움인가 정리본인가 — 응답 머리 `x-rra-form`. 모르면 null */
  form: FormMode | null;
}
export async function downloadReport(id: string): Promise<ReportFile> {
  const res = await rawRequest(`${V}/docs/${enc(id)}/hwpx`);
  const form = res.headers.get("x-rra-form");
  return {
    blob: await res.blob(),
    filename: filenameFromDisposition(res.headers.get("content-disposition"), "report.hwpx"),
    form: form === "original" || form === "outline" ? form : null,
  };
}
export const DOWNLOADED: Record<FormMode | "unknown", string> = {
  original: "양식 원본의 칸을 채운 한글 파일을 내려받았습니다.",
  outline: "서버에 양식 원본이 없어 항목 정리본으로 내려받았습니다. 별지 서식의 모양이 아닙니다.",
  unknown: "한글 파일을 내려받았습니다.",
};
/** 원본의 표는 "글자처럼 취급"이라 한 쪽을 넘는 칸이 잘려 보일 수 있다 — 원본을 채운 파일에만 붙인다 */
export const LONG_CELL_NOTE = "글이 긴 칸은 한/글에서 한 쪽을 넘는 부분이 보이지 않을 수 있으니 열어서 확인해 주십시오.";
export const BLANK_FILE = "적힌 내용이 없어 빈 양식으로 내려받습니다.";
export const NO_FORM_FILE = "서식 없이 붙인 보고서라 한글 파일로 내려받을 수 없습니다. 보고서를 새로 붙여 내용을 옮기면 내려받을 수 있습니다.";
export const UNFILLED_HINT = "적은 내용은 그대로 남아 있습니다. 양식 원본과 앱이 맞지 않으니 관리자에게 알려 주십시오.";
