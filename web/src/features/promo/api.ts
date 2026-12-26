/** 연구과제 홍보문 API (ADR 0106, 덧붙임 — 시작·중간·종료) — `/v1/promo…`(기능 id·경로는 처음 이름 그대로). 응답 글은 수집 자료·AI·사용자의 글(비신뢰) — 글자로만 그린다.
 *  고르기 목록의 `ref` 는 다시 보낼 때만 쓰고 화면에 그 번호를 그리지 않는다. 초안 응답에는 저장소 문서 번호가 없다. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { rawRequest, request } from "@/api/client";
import { filenameFromDisposition } from "@/api/endpoints-format";
import { keys } from "@/api/hooks";
import { projectKeys } from "@/features/projects/api";

const V = "/v1";
const enc = encodeURIComponent;

export type PromoKind = "press" | "news" | "video";
export type PromoStage = "start" | "interim" | "final";
/** 특허 안내 — none / caution(출원 전 주의 + 기술 세부 제외) / filed_notice(출원 완료 표시 — 안내 한 줄) */
export type PatentNotice = "none" | "caution" | "filed_notice";
export interface CautionView {
  patent: PatentNotice;
  on: boolean;
  title: string | null;
  text: string | null;
  filed_notice: string | null;
  /** 사람이 고친 글에 든 "기술 세부로 보이는 낱말" 경고(저장은 막지 않는다) — 초안 응답에만 */
  method_warning?: string | null;
}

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
  /** 공유받은 사람의 응답에는 과제·고침 표시·근거 갈래·경고 낱말·버린 수·AI 상태가 없다(서버 허용 목록, ADR 0125) */
  project_id?: string | null;
  updated_at: string;
  shared: boolean;
  editable: boolean;
  edited?: boolean;
  stage: PromoStage;
  stage_label: string;
  /** "홍보 단계: 시작" — 화면 맨 위·한글 파일 첫 줄 */
  stage_line: string;
  /** summary = 공시 요약문, project = 과제 폴더 문서 */
  basis?: "summary" | "project";
  /** "초안 — 홍보 담당 확인 전 배포하지 마십시오" */
  notice: string;
  caution: CautionView;
  /** 사람이 고친 글의 단계 규칙 위반 경고(저장은 막지 않는다) */
  stage_warning?: string | null;
  /** 공개 확인 — needed 면 confirmed 뒤에만 한글 파일을 내려받는다(서버도 409) */
  confirm: { needed: boolean; confirmed: boolean; label: string | null };
  source: { title: string; year?: number | null; department?: string; line: string };
  kinds: { key: PromoKind; label: string }[];
  press: PressDraft | null;
  news: NewsDraft | null;
  video: VideoDraft | null;
  dropped?: number;
  dropped_notice?: string | null;
  ai?: { ok: boolean; called: boolean; notice: string | null };
}
export interface PromoRow {
  doc_id: string;
  title: string;
  source_title: string;
  source_year: number | null;
  stage: PromoStage;
  stage_label: string;
  confirmed: boolean;
  kinds: string[];
  version: number;
  project_id: string | null;
  updated_at: string;
}
export interface DraftIn {
  stage?: PromoStage;
  source_ref?: { doc_id: string } | null;
  source_docs?: string[] | null;
  /** 중간·완료를 모르는 보고서에 화면에서 고른 값 — 그 문서에도 남는다 */
  report_phases?: Record<string, "interim" | "final"> | null;
  kinds: PromoKind[];
  project_id?: string | null;
}
/** 과제 폴더 문서 근거 한 줄 — `ref` 는 다시 보낼 때만(화면에 그리지 않는다) */
export interface StageSourceRow {
  ref: { doc_id: string };
  kind: "research_plan" | "proposal" | "report" | "slides";
  kind_label: string;
  title: string;
}
export interface StageRow {
  stage: PromoStage;
  label: string;
  sources: StageSourceRow[];
  /** 중간인지 완료인지 모르는 보고서 — 화면이 묻는다(중간·종료 단계) */
  ask: StageSourceRow[];
  ask_notice: string | null;
  /** 내용(서식 값)이 없어 자료로 쓰이지 않는 보고서 */
  empty: StageSourceRow[];
  empty_notice: string | null;
  missing: string | null;
  caution: CautionView;
  confirm_needed: boolean;
  /** 종료의 공시 요약문으로 만들 때 확인이 필요한가(늘 false) — 시작·중간은 null */
  summary_confirm_needed: boolean | null;
}
export interface StageOptions {
  project: { id: string; title: string };
  project_stage: string;
  default_stage: PromoStage;
  stages: StageRow[];
}
export interface SourcesOut {
  sources: PromoSourceRow[];
  hidden: number;
  hidden_notice: string | null;
}
/** 관리자 — 맞춘 알리오 항목(종류 이름·공시 번호·연도·공개 여부). 문서 번호는 오지 않는다 */
export interface DisclosureAlio {
  kind: "summary" | "catalog";
  kind_label: string;
  number: string;
  year: number | null;
  /** 그 연도의 기준 — 연구기간 끝 연도(period)·공시 연도(published) */
  basis: "period" | "published" | null;
  /** "연구 종료 2024" / "공시 2025" */
  year_label: string;
  /** "요약문 연구 종료 2024 · 알리오 공시 2025" — 요약문의 연구 종료 연도를 알 때 */
  years_line: string | null;
  /** 공시 연도 기준으로 맞춘 것의 확인 안내(서버 문구) — 아니면 null */
  check_note: string | null;
  status: "open" | "closed" | null;
  status_label: string;
  /** 미리보기에서만 — 알리오 항목의 제목(그때 읽은 것, 저장하지 않는다) */
  title?: string;
}
/** 관리자 — 원문공개 여부를 알 수 없는 공시 요약문 한 줄 */
export interface DisclosureRow {
  ref: { doc_id: string };
  title: string;
  year: number | null;
  department: string;
  on: boolean;
  on_since: string | null;
  /** 누가 켜거나 껐나 — 알리오 자료(alio)·관리자(admin)·아직 아무도(null) */
  source: "alio" | "admin" | null;
  /** 알리오에서 비공개로 확인됨 — 켤 수 없다 */
  locked: boolean;
  /** 상태 한 줄("알리오에서 공개 확인" 등 — 서버가 정한 문구) */
  note: string | null;
  alio: DisclosureAlio | null;
  /** 처음 상태로 되돌린 적 있음(ADR 0112) — 알리오 자료로 채울 때 골라야 채워진다 */
  reset?: boolean;
  /** 되돌린 날짜 */
  reset_at?: string | null;
}
/** 목록 요약 — count·on_count·hidden_count 는 처음 뜻 그대로, 나머지는 알리오 자료로 채운 결과(ADR 0107) */
export interface DisclosureSummary {
  count: number;
  on_count: number;
  hidden_count: number;
  auto_on_count: number;
  alio_closed_count: number;
  /** 처음 상태로 되돌린 적 있는(채울 때 골라야 하는) 요약문 수 */
  reset_count?: number;
  /** 공개 여부를 읽은(맞출 수 있는) 알리오 항목 수 */
  alio_items: number;
  /** 앱에 들어온 알리오 항목 수 */
  alio_seen: number;
  alio_notice: string | null;
  broken_notice: string | null;
}
export interface DisclosureList extends DisclosureSummary {
  rows: DisclosureRow[];
}
/** 여러 건 켜기·끄기 결과 — 켤 수 없는 것은 건너뛰고 사유별 건수(skipped) */
export interface DisclosureBulk extends DisclosureList {
  changed: number;
  same: number;
  skipped: Record<string, number>;
  skipped_count: number;
  notice: string;
}
export interface DisclosureFillLine {
  /** 고른 줄을 다시 보낼 때만 쓴다(화면에 그리지 않는다) */
  ref: { doc_id: string };
  /** 골라야 채워지는 줄(공시 연도 기준·처음 상태로 되돌린 적 있음) — 체크를 끈 채로 보인다 */
  needs_pick: boolean;
  /** 처음 상태로 되돌린 적이 있어서 골라야 하는 줄(그 줄에만 온다) */
  was_reset?: boolean;
  /** 그 줄의 안내(서버 문구) */
  pick_note?: string | null;
  title: string;
  year: number | null;
  department: string;
  /** 할 일("새로 켬"·"이미 켜짐" 등 — 서버가 정한 문구) */
  action: string;
  alio: DisclosureAlio;
}
export interface DisclosureAmbiguousLine {
  title: string;
  year: number | null;
  department: string;
  reason: string;
  candidates: number;
}
/** 알리오 자료로 채우기 — applied=false 는 미리보기(저장 없음) */
export interface DisclosureFill extends DisclosureSummary {
  applied: boolean;
  fill: {
    matched_open: number;
    matched_closed: number;
    ambiguous: number;
    unmatched: number;
    turned_on: number;
    locked: number;
    turned_off: number;
    admin_conflict: number;
    kept_off: number;
    /** 골라야 채워지는 수(공시 연도 기준 + 처음 상태로 되돌린 적 있음) */
    awaiting_pick: number;
  };
  /** `fill.awaiting_pick` 가운데 처음 상태로 되돌린 적이 있어서(또는 되돌린 기록을 읽지 못해서) 골라야 하는 수 */
  awaiting_reset_pick?: number;
  /** 되돌린 기록을 읽지 못한다 — 처음 상태인 요약문을 모두 골라야 채운다 */
  reset_lost?: boolean;
  /** 그때의 안내(서버 문구) */
  reset_lost_notice?: string | null;
  preview: { open: DisclosureFillLine[]; closed: DisclosureFillLine[]; ambiguous: DisclosureAmbiguousLine[]; truncated: boolean };
  notice: string;
}
export interface PromoEdit {
  press?: Omit<PressDraft, "contact">;
  news?: NewsDraft;
  video?: VideoDraft;
}

export const promoKeys = {
  all: [...keys.runs, "promo"] as const,
  sources: (q: string) => [...keys.runs, "promo-sources", q] as const,
  stages: (projectId: string) => [...keys.runs, "promo-stages", projectId] as const,
  disclosure: [...keys.runs, "promo-admin-disclosure"] as const,
  one: (id: string) => [...keys.runs, "promo-doc", id] as const,
};

export const listPromos = () => request<{ promos: PromoRow[] }>(`${V}/promo`);
export const searchSources = (q: string) => request<SourcesOut>(`${V}/promo/sources?q=${enc(q)}`);
export const getStages = (projectId: string) => request<StageOptions>(`${V}/promo/stages?project_id=${enc(projectId)}`);
/** 공개 확인 — ok=true 남김, false 지움 */
export const confirmPromo = (id: string, ok: boolean) =>
  request<{ promo: Promo; saved: boolean }>(`${V}/promo/${enc(id)}/confirm`, { method: "POST", body: { ok } });
export const getDisclosure = () => request<DisclosureList>(`${V}/promo/admin/disclosure`);
export const setDisclosure = (docId: string, on: boolean) =>
  request<{ row: DisclosureRow }>(`${V}/promo/admin/disclosure`, { method: "POST", body: { doc_id: docId, on } });
/** 여러 건 — 한 번에 500건까지(서버 상한). 켤 수 없는 것은 그 건만 건너뛴다 */
export const setDisclosureMany = (docIds: string[], on: boolean) =>
  request<DisclosureBulk>(`${V}/promo/admin/disclosure`, { method: "POST", body: { doc_ids: docIds, on } });
/** 알리오 자료로 채우기 — apply=false 미리보기, true 채움(AI·외부 호출 없음). 공시 연도 기준으로 맞춘 줄은 docIds 로 고른 것만 채운다 */
/** 처음 상태로 되돌리기(ADR 0112) — 어느 상태에서든(잠긴 것·관리자가 끈 것·켜진 것). 켜지는 것은 없다 */
export const resetDisclosure = (docIds: string[]) =>
  request<DisclosureBulk>(`${V}/promo/admin/disclosure/reset`, { method: "POST", body: { doc_ids: docIds } });
/** 알리오 자료로 채우기 — 공시 연도 기준으로 맞춘 줄과 처음 상태로 되돌린 적 있는 줄은 doc_ids 로 고른 것만 */
export const fillDisclosure = (apply: boolean, docIds?: string[]) =>
  request<DisclosureFill>(`${V}/promo/admin/disclosure/fill`, { method: "POST", body: docIds ? { apply, doc_ids: docIds } : { apply } });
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

export function useStages(projectId: string) {
  return useQuery({ queryKey: promoKeys.stages(projectId), queryFn: () => getStages(projectId), enabled: projectId !== "", ...FRESH });
}

export function useDisclosure() {
  return useQuery({ queryKey: promoKeys.disclosure, queryFn: getDisclosure, ...FRESH });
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
