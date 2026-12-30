/** 연구보고서 API — `/v1/final-reports…` (ADR 0137, 계약 K2_CONTRACT).
 *  모델의 꼴은 서버에서 만든 `schema.d.ts` 를 쓰고, 여기에는 응답이 그것을 담는 겉모양만 적는다.
 *  글은 모두 올린 파일·AI·사람에게서 온 비신뢰 텍스트다 — 글자로만 그린다. */
import * as React from "react";
import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { projectKeys } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";
import type { components } from "./schema";

type Schemas = components["schemas"];
/** 응답에는 기본값이 있는 칸도 늘 들어 있다 */
type Filled<T> = T extends (infer U)[] ? Filled<U>[] : T extends object ? { [K in keyof T]-?: Filled<Exclude<T[K], undefined>> } : T;
type Seen<K extends keyof Schemas> = Filled<Schemas[K]>;

/** 원문과 견주어 볼 문장과 까닭(서버의 글) */
export type Check = Seen<"CheckNote">;
/** 목차를 바꾸면서 자리를 잃은, 사람이 고친 글 */
export interface Displaced {
  id: string;
  title: string;
  text: string;
}
export type Report = Seen<"FinalReport">;
export type Chapter = Seen<"Chapter">;
export type Paragraph = Seen<"Paragraph">;
export type TableBlock = Seen<"TableBlock">;
export type FigureBlock = Seen<"FigureBlock">;
export type Block = Paragraph | TableBlock | FigureBlock;
export type Ref = Seen<"Ref">;
export type Plan = Seen<"ReportPlan">;
export type PlanChapter = Seen<"PlanChapter">;
export type PlanSection = Seen<"PlanSection">;
export type SourceBlock = Seen<"SourceBlock">;
/** used — 이 자료를 근거로 쓴 문단과 표·그림의 수(서버가 센다). 옛 서버에는 없다 */
export type SourceEntry = Omit<Seen<"SourceEntry">, "sha"> & { used?: { paragraphs: number; objects: number } };
export type Unit = Omit<Seen<"SourceUnit">, "blocks"> & { objects: string[] };
export type Missing = Seen<"Missing">;
export type FoundValue = Seen<"FoundValue"> & { note: string };
/** 고른 숫자로 바뀌지 않고 남은 자리. `sentence` 가 비면 채우지 못한 문단이다 */
export interface LeftPlace {
  chapter: string;
  section: string;
  paragraph: string;
  sentence: string;
  chosen: string | null;
  value: string;
}
/** `left` 는 서버가 주지 않을 수 있다(없으면 남은 자리가 없다고 본다) */
export type Conflict = Omit<Seen<"NumberConflict">, "sides" | "unit" | "hidden" | "cleared"> & { applied: boolean; left?: LeftPlace[]; sides: (Seen<"NumberSide"> & { note: string })[] };
/** 고르지 않은 값이 든 표·그림 — 그 아래에 보일 한 줄. 저장하지 않는 서버의 글이다 */
export interface ObjectNotice {
  id: string;
  text: string;
}
/** 고르지 않은 값이 든 제목 — 장·절·부록의 id, 표지 제목은 `front` */
export interface TitleNotice {
  id: string;
  value: string;
  chosen: string | null;
}
export type Job = Seen<"ReportJob"> & { progress: { done: number; total: number; percent: number } };
export type NewReport = Schemas["FinalReportNewIn"];

export interface Limits {
  max_sources: number;
  max_file_bytes: number;
  max_total_bytes: number;
}
export interface About {
  about: string;
  formats: string[];
  limits: Limits;
}
export interface NumberRow {
  id: string;
  number: string;
  heading: string;
  caption: string;
  inline: string;
}
/** 참고문헌 한 줄 — `numbers` 안에 번호 차례대로 들어 있다 */
export interface ReferenceRow {
  id: string;
  number: string;
  text: string;
}
export interface Labels {
  front: Record<string, string>;
  summary: Record<string, string>;
  bibliographic: Record<string, string>;
}
interface BaseView {
  doc_id: string;
  version: number;
  title: string;
  kind_label: string;
  updated_at: string;
  report: Report;
  numbers: (NumberRow | ReferenceRow)[];
  notes: { id: string; text: string }[];
  labels: Labels;
}
/** 읽기만 하는 사람 — 공유받은 사람(shared)과 관리자. 자료·확인할 것이 없다 */
export interface ReadView extends BaseView {
  shared: boolean;
  editable: false;
}
export interface OwnView extends BaseView {
  shared: false;
  editable: true;
  project_id: string | null;
  broken: { paragraph: string; word: string }[];
  sources: SourceEntry[];
  outline_ready: boolean;
  number_conflicts: Conflict[];
  /** 다시 쓰거나 AI 가 같은 대상인지 가려 볼 문단의 수 */
  numbers_pending: number;
  /** 옛 서버에는 없다 */
  object_notices?: ObjectNotice[];
  title_notices?: TitleNotice[];
  /** 표시가 붙은 문단의 수 */
  checks_pending: number;
  displaced: Displaced[];
  missing: Missing[];
  found: FoundValue[];
  limits: Limits;
}
export type ReportView = OwnView | ReadView;

export interface Version {
  version: number;
  saved_at: string;
  /** 무엇을 하며 저장했는지 — 서버의 글 */
  label: string;
}

export interface Outline {
  version: number;
  plan: Plan | null;
  units: Unit[];
  objects: { id: string; kind: "table" | "figure"; title: string; page: number | null }[];
  unused_units: string[];
  unused_objects: string[];
}
export interface CheckItem {
  paragraph: string;
  where: string;
  text: string;
}
export interface CheckResult {
  paragraphs: number;
  unsourced: CheckItem[];
  copied: CheckItem[];
  unsourced_count: number;
  copied_count: number;
  /** 직접 고친 문단이 남은 출처와 맞지 않을 수 있는 곳. 옛 서버에는 없다 */
  mismatched?: CheckItem[];
  mismatched_count?: number;
}
export interface SourcePiece {
  source: { id: string; name: string; title: string };
  block: Omit<SourceBlock, "basis">;
}

const V = "/v1/final-reports";
const enc = encodeURIComponent;
const at = (id: string) => `${V}/${enc(id)}`;
type One = { final_report: ReportView };

export const imageUrl = (id: string, sha: string) => `${at(id)}/images/${enc(sha)}`;
export const getPiece = (id: string, ref: Pick<Ref, "source" | "block">) =>
  request<SourcePiece>(`${at(id)}/sources/${enc(ref.source)}/blocks/${enc(ref.block)}`);

async function file(path: string, fallback: string) {
  const res = await rawRequest(path);
  return { blob: await res.blob(), filename: filenameFromDisposition(res.headers.get("content-disposition"), fallback), notices: Number(res.headers.get("x-rra-notices") ?? 0) };
}
export const downloadOriginal = (id: string, source: string) => file(`${at(id)}/sources/${enc(source)}/file`, "original");
export const downloadHwpx = (id: string) => file(`${at(id)}/hwpx`, "final-report.hwpx");
export const getNotices = (id: string) => request<{ notices: { message: string; count: number }[] }>(`${at(id)}/hwpx/notices`);
export const checkCitations = (id: string) => request<CheckResult>(`${at(id)}/check`, { method: "POST" });

export const reportKeys = {
  about: ["final-report", "about"] as const,
  one: (id: string) => ["final-report", id, "doc"] as const,
  outline: (id: string) => ["final-report", id, "outline"] as const,
  versions: (id: string, version: number) => ["final-report", id, "versions", version] as const,
  progress: (id: string) => ["final-report", id, "progress"] as const,
  piece: (id: string, ref: Ref) => ["final-report", id, "piece", ref.source, ref.block] as const,
};

export function useAbout() {
  return useQuery({ queryKey: reportKeys.about, queryFn: () => request<About>(`${V}/about`), staleTime: Infinity });
}

export function useReport(id: string) {
  return useQuery({ queryKey: reportKeys.one(id), queryFn: () => request<One>(at(id)), enabled: id !== "", staleTime: 0, select: (d) => d.final_report });
}

export function useOutline(id: string, enabled: boolean) {
  return useQuery({ queryKey: reportKeys.outline(id), queryFn: () => request<{ outline: Outline }>(`${at(id)}/outline`), enabled, staleTime: 0, select: (d) => d.outline });
}

/** 저장할 때마다 목록이 늘어 지금 버전을 열쇠에 둔다 */
export function useVersions(id: string, version: number, enabled: boolean) {
  return useQuery({ queryKey: reportKeys.versions(id, version), queryFn: () => request<{ versions: Version[] }>(`${at(id)}/versions`), enabled, staleTime: 0, select: (d) => d.versions });
}

const ACTIVE: Job["status"][] = ["queued", "running", "stopping"];
export const isActive = (job: Job | null | undefined): boolean => !!job && ACTIVE.includes(job.status);
type ProgressOut = { job: Job | null; version?: number };
export const POLL_MS = 2_000;

/** 쓰는 동안만 2초마다. 장이 끝나 문서의 버전이 오르면 본문을 새로 읽는다 */
export function useProgress(id: string, version: number, enabled: boolean) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: reportKeys.progress(id),
    queryFn: () => request<ProgressOut>(`${at(id)}/progress`),
    enabled,
    staleTime: 0,
    refetchInterval: (query) => (isActive(query.state.data?.job) ? POLL_MS : false),
  });
  const newest = q.data?.version ?? 0;
  React.useEffect(() => {
    if (enabled && newest > version) refresh(qc, id);
  }, [qc, id, enabled, newest, version]);
  return q;
}

/** 거절되면 다른 창에서 쓰기가 시작됐을 수도 있다 — 진행 상태도 함께 새로 읽는다 */
function refused(qc: QueryClient, id: string) {
  refresh(qc, id);
  void qc.invalidateQueries({ queryKey: reportKeys.progress(id) });
}

function refresh(qc: QueryClient, id: string) {
  void qc.invalidateQueries({ queryKey: reportKeys.one(id) });
  void qc.invalidateQueries({ queryKey: reportKeys.outline(id) });
}

/** 저장 응답을 화면에 바로 반영한다 */
function useStored(id: string) {
  const qc = useQueryClient();
  return (out: One) => {
    qc.setQueryData(reportKeys.one(id), out);
    void qc.invalidateQueries({ queryKey: reportKeys.outline(id) });
    if (out.final_report.editable && out.final_report.project_id) void qc.invalidateQueries({ queryKey: projectKeys.one(out.final_report.project_id) });
  };
}

function useChange<A>(id: string, send: (args: A) => Promise<One>) {
  const qc = useQueryClient();
  return useMutation({ mutationFn: send, onSuccess: useStored(id), onError: () => refused(qc, id) });
}

export function useCreateReport(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NewReport) => request<One>(`${V}?project_id=${enc(projectId)}`, { method: "POST", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: projectKeys.one(projectId) }),
  });
}

export function useAddSource(id: string) {
  const qc = useQueryClient();
  const stored = useStored(id);
  return async (f: File, signal: AbortSignal) => {
    try {
      stored(await request<One>(`${at(id)}/files?name=${enc(f.name)}`, { method: "POST", rawBody: f, signal }));
    } catch (e) {
      refused(qc, id); // 취소했어도 서버가 이미 받았을 수 있다
      throw e;
    }
  };
}
export const useDropSource = (id: string) => useChange(id, (source: string) => request<One>(`${at(id)}/sources/${enc(source)}`, { method: "DELETE" }));
export const useChooseNumber = (id: string) =>
  useChange(id, ({ number, ...body }: { number: string; base_version: number; value: string | null }) => request<One>(`${at(id)}/numbers/${enc(number)}`, { method: "PUT", body }));
export const useAcceptFound = (id: string) => useChange(id, (body: Schemas["FinalReportFoundIn"]) => request<One>(`${at(id)}/found`, { method: "POST", body }));
export const useConfirmOutline = (id: string) => useChange(id, (body: { base_version: number; plan: Plan }) => request<One>(`${at(id)}/outline`, { method: "PUT", body }));

/** 내용 저장 — 이 화면에서는 [확인했습니다]로 견주어 볼 문장의 표시를 빼는 데만 쓴다 */
export const useSaveContent = (id: string) => useChange(id, (body: { base_version: number; content: Report }) => request<One>(at(id), { method: "PUT", body }));
export const useRestore = (id: string) => useChange(id, (body: { base_version: number; version: number }) => request<One>(`${at(id)}/restore`, { method: "POST", body }));
export const useDropDisplaced = (id: string) => useChange(id, (text: string) => request<One>(`${at(id)}/displaced/${enc(text)}`, { method: "DELETE" }));

export function useProposeOutline(id: string) {
  const qc = useQueryClient();
  return useAiCall(async (_: void, signal: AbortSignal) => {
    const out = await request<{ outline: Outline }>(`${at(id)}/ai/outline`, { method: "POST", signal }).catch((e: unknown) => {
      refused(qc, id);
      throw e;
    });
    qc.setQueryData(reportKeys.outline(id), out);
    void qc.invalidateQueries({ queryKey: reportKeys.one(id) });
    return out;
  });
}

export type JobAction = { do: "write"; chapters?: string[] } | { do: "numbers" } | { do: "stop" };
export function useJobAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: JobAction) =>
      action.do === "stop"
        ? request<ProgressOut>(`${at(id)}/stop`, { method: "POST" })
        : request<ProgressOut>(`${at(id)}/ai/${action.do}`, { method: "POST", body: action.do === "write" ? { chapters: action.chapters ?? null } : undefined }),
    onSuccess: (out) => {
      qc.setQueryData<ProgressOut>(reportKeys.progress(id), (old) => ({ ...old, ...out }));
      void qc.invalidateQueries({ queryKey: reportKeys.progress(id) });
    },
    onError: () => void qc.invalidateQueries({ queryKey: reportKeys.progress(id) }),
  });
}

export function usePiece(id: string, ref: Ref) {
  return useQuery({ queryKey: reportKeys.piece(id, ref), queryFn: () => getPiece(id, ref), staleTime: Infinity, retry: false });
}
