/** 주간·월간 정기 보고서 API — `/v1/periodicals…` (ADR 0147, 계약 docs/contracts/periodicals.md).
 *  모델의 꼴은 서버에서 만든 `schema.d.ts` 를 쓰고, 여기에는 응답이 그것을 담는 겉모양만 적는다.
 *  글은 모두 수집 자료·AI·사람에게서 온 비신뢰 텍스트다 — 글자로만 그린다. */
import * as React from "react";
import { useIsMutating, useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { isApiError, rawRequest, request } from "@/api/client";
import { useSessionEpoch } from "@/features/notifications/sessionTag";
import { filenameFromDisposition } from "@/api/endpoints-format";
import type { components } from "./schema";

type Schemas = components["schemas"];
/** 응답에는 기본값이 있는 칸도 늘 들어 있다 */
type Filled<T> = T extends (infer U)[] ? Filled<U>[] : T extends object ? { [K in keyof T]-?: Filled<Exclude<T[K], undefined>> } : T;
type Seen<K extends keyof Schemas> = Filled<Schemas[K]>;

export type Kind = "weekly" | "monthly";
export type Weekly = Seen<"WeeklyContent">;
export type Monthly = Seen<"MonthlyContent">;
export type Content = Weekly | Monthly;
export type Sentence = Seen<"Sentence">;
export type BigFigure = Seen<"BigFigure">;
export type Measure = Seen<"Measure">;
export type Diagram = Seen<"BeforeAfter"> | Seen<"Flow"> | Seen<"Principle"> | Seen<"Bars">;
export type Highlight = Seen<"Highlight">;
export type NewsRow = Seen<"NewsRow">;
export type FieldPage = Seen<"FieldPage">;
export type StudyBox = Seen<"Research">;
export type AiProposal = Seen<"AiProposal">;
export type NoteBlock = Seen<"NoteBlock">;
export type Item = Omit<Seen<"NewsItem">, "terms" | "facts"> & { date_label: string; source_line: string };
export type Problem = Seen<"Problem">;
export type Job = Seen<"PeriodicalJob">;
export type Palette = Seen<"Palette">;
export type Strip = Seen<"Strip">;
export type LaneResult = Seen<"LaneResult">;
export type CoverImage = Seen<"CoverImage"> & { url: string };
export type CoverWork = Omit<Seen<"Cover">, "images" | "strip"> & { images: CoverImage[]; strip: Strip | null };
/** 자료와 뜻이 다르거나 견주지 못한 글 하나 */
export type CompareRow = Pick<Seen<"Compared">, "key" | "confirmed" | "found"> & { slot: string; label: string; text: string; by: "ai" | "person"; /** unread: 본문을 다시 읽지 못해 요약과만 견주었다 */ state: "different" | "unknown" | "unread"; /** 견준 소식의 번호 */ sources: string[] };
/** 연구 후보 하나 — 고를 수 있는지(`usable`)와 걸리는 점은 서버가 정한다 */
export interface Candidate {
  id: string;
  side: "world" | "home";
  title: string;
  label: string;
  line: string;
  source_line: string;
  url: string;
  summary: string;
  fit: Seen<"Fit"> | null;
  usable: boolean;
  notes: string[];
  written: boolean;
}
/** 연구 칸을 둘 자리. 찾기 전에는 검색어와 건수가 없다 */
export interface Seat {
  slot: string;
  label: string;
  searched: boolean;
  stale: boolean;
  candidates: Candidate[];
  picks: string[];
  /** 담당자가 골랐다 — 빈 `picks` 는 칸을 두지 않는다는 뜻 */
  chosen: boolean;
  query?: { topic: string; ko: string[]; en: string[] };
  found?: number;
  left_out?: number;
  failed?: { source: string; label: string; reason: LaneResult["failed"][number]["reason"] }[];
}
export interface ImpliedFound {
  lead: string;
  point: string;
  rows: { id: string; title: string; reading: string; reason: string; facts: { label: string; text: string; sources: string[] }[]; usable: boolean; notes: string[]; picked: boolean }[];
}
export interface StudyWork {
  seats: Seat[];
  implied: ImpliedFound | null;
}
export type Entry = Omit<Schemas["PeriodicalEntryIn"], "base_version" | "replace">;
export type CoverChange = Omit<Schemas["PeriodicalCoverIn"], "base_version">;

interface Named {
  id: string;
  label: string;
}
/** 만들 수 없는 사람에게는 고를 것들을 보내지 않는다 */
export interface ReadAbout {
  can_make: false;
  /** 초안 알림을 받는가 — 서버가 직원에게 허락할 때만 있다 */
  notify?: boolean;
}
/** 만드는 사람(관리자)이 고를 것들 */
export interface About {
  can_make: true;
  kinds: (Named & { id: Kind; palette: string; strip: Strip })[];
  lanes: Named[];
  fields: Named[];
  sources: (Named & { enabled: boolean })[];
  palettes: Palette[];
  /** 주간의 표지 글자가 더 커서 제목 상한이 따로 있다(`cover_title_weekly`) */
  limits: { cover_title: number; cover_title_weekly?: number; cover_subtitle: number; word: number; entry_text: number; pictures: number; month_highlights: number; month_proposals: number; /** 분야 쪽에 싣는 그 밖의 소식의 상한 */ field_others?: number; /** 한 번에 그리는 장수와 한 장의 예상 비용 — 보내지 않는 서버도 있다 */ pictures_per_round?: number; picture_usd?: number };
}
export interface PeriodRow {
  id: string;
  start: string;
  end: string;
  label: string;
  range_label: string;
  /** 끝난 기간인가. 아니면 말일에 미리 만드는 이달이다 */
  over: boolean;
  exists: boolean;
}
interface Head {
  id: string;
  kind: Kind;
  kind_label: string;
  period_label: string;
  range_label: string;
  number: number | null;
  edition: number;
  /** 가장 새 확정본의 판 — 0 이면 아직 없다 */
  published: number;
  status: "draft" | "fixed";
  fixed_at: string;
  title: string;
  subtitle: string;
  cover: string;
}
/** `working`(고치는 중인 판이 있다)과 `scheduled`(예약이 만든, 아직 확정한 적 없는 초안)는 관리자에게만 */
export type Row = Head & { edition_url: string; working?: boolean; scheduled?: boolean; unreadable?: false };
/** 읽지 못한 호 — 목록에서 사라지지 않게 */
export interface BrokenRow {
  id: string;
  unreadable: true;
}
export type ReadIssue = Head & { editable: false; version?: undefined };
export interface Week {
  start: string;
  end: string;
  label: string;
  /** 확정된 주간호 — 없으면 빈칸 */
  issue: string;
  number: number | null;
  /** 몇 번째 판 — 확정한 것이 없으면 null */
  edition: number | null;
  /** fixed: 확정한 주간호 / draft: 만들었지만 확정 전 / none: 없음 */
  state: "fixed" | "draft" | "none";
  choice: "" | "find" | "skip";
}
export type StepKey = "period" | "find" | "pick" | "cover" | "edit" | "fix";
export interface StepRow {
  key: StepKey;
  label: string;
  state: "done" | "now" | "todo";
}
export type Plan = Seen<"MonthPlan">;
export type MakeIssue = Head & {
  editable: boolean;
  version: number;
  scheduled: boolean;
  /** 쪽의 모양 — 빈칸은 옛 모양, fields6 은 분야마다 한 쪽, research6 은 거기에 연구 칸과 시사점 */
  layout: "" | "fields6" | "research6";
  /** 연구 후보와 시사점 후보를 고를 수 있다 */
  has_studies: boolean;
  /** 연구 칸에 실은 연구 — 소식과 번호를 함께 센다 */
  studies: Item[];
  /** 분야마다 한 쪽인 모양으로 바꿀 수 있는 초안이다 */
  can_convert: boolean;
  /** 이 호의 분야 — 쪽의 차례 */
  field_specs: (Named & { about: string })[];
  /** 모양을 바꾼 응답에만 — 옮기지 못한 소식 따위 */
  notices?: string[];
  steps: StepRow[];
  lanes: LaneResult[];
  items: Item[];
  picks: string[];
  lead: string;
  weeks: Week[];
  /** 재료로 쓴 주간호와 그때의 판. changed: 그 뒤 바뀐 것(없으면 빈 글) / kept: 알고도 그대로 두기로 했다 */
  made_from: { issue: string; number: number | null; edition: number; kept: boolean; changed: string }[];
  plan: Plan | null;
  cover_work: CoverWork;
  /** 제목이 AI 의 첫 후보 그대로다 — 담당자가 고르거나 고쳐 써야 확정된다 */
  cover_suggested: boolean;
  pictures_left: number;
  cost: { pictures_usd: number; pictures: number; unpriced_pictures: number; text_usd: number; unpriced_calls: number; total_usd: number; notice: string };
  content: Content | null;
  slots: Record<string, string>;
  /** 이어 쓸 묶음 — 글이 없거나 심층 주제가 바뀐 것 */
  to_write: string[];
  /** 쪽에 맞추느라 앱이 내린 글 */
  lowered: { id: string; label: string; text: string }[];
  problems: Problem[];
  /** `needed` = 아직 견주지 않은 글의 수 */
  compare: { enabled: boolean; needed: number; rows: CompareRow[] };
  /** 끝나지 않은 달에 만들었으면 "12월 31일 오전 기준" — 아니면 빈칸 */
  as_of: string;
  over: boolean;
  /** 담당자가 사람 이름이 아니라고 확인한 말 */
  not_names: { key: string; word: string; near: string; label: string }[];
  advice: string[];
  job: Job | null;
};
export type Issue = ReadIssue | MakeIssue;
export const isMaking = (issue: Issue): issue is MakeIssue => issue.version !== undefined;

const V = "/v1/periodicals";
const at = (id: string) => `${V}/${encodeURIComponent(id)}`;
const withEdition = (url: string, edition: number | null) => (edition ? `${url}?edition=${edition}` : url);

/** 쪽 보기의 주소. `version` 은 고칠 때마다 새로 그리게 하는 표시일 뿐 서버는 읽지 않는다 */
export const pagesUrl = (id: string, { edition, version }: { edition: number | null; version?: number }) =>
  edition ? withEdition(`${at(id)}/pages`, edition) : `${at(id)}/pages${version ? `?v=${version}` : ""}`;
export const defaultCoverUrl = (id: string) => `${at(id)}/images/default`;

export type FileKind = "pdf" | "hwpx";
export async function download(id: string, kind: FileKind, edition: number | null) {
  const res = await rawRequest(withEdition(`${at(id)}/${kind}`, edition));
  return { blob: await res.blob(), filename: filenameFromDisposition(res.headers.get("content-disposition"), `${id}.${kind}`) };
}

export const issueKeys = {
  all: ["periodicals"] as const,
  about: ["periodicals", "about"] as const,
  schedule: ["periodicals", "schedule"] as const,
  list: ["periodicals", "list"] as const,
  /** 끝의 꼬리표는 로그인마다 달라진다 — 같은 탭의 다음 사람에게 보이지 않게 */
  costs: (epoch: number) => ["periodicals", "costs", epoch] as const,
  periods: (kind: Kind) => ["periodicals", "periods", kind] as const,
  one: (id: string, edition: number | null) => ["periodicals", "one", id, edition ?? 0] as const,
  studies: (id: string) => ["periodicals", "studies", id] as const,
  progress: (id: string) => ["periodicals", "progress", id] as const,
};

export interface Costs {
  month: string;
  month_usd: number;
  month_unpriced: number;
  before_usd: number;
  before_note: string;
  /** 읽지 못한 기록의 줄 수 */
  unread: number;
  cap_usd: number;
  notice_usd: number;
  issues: { issue: string; exists: boolean; kind_label: string; label: string; usd: number; before_usd: number; unpriced: number; high: boolean; by_kind: { label: string; usd: number }[] }[];
}
export function useCosts() {
  const epoch = useSessionEpoch();
  return useQuery({ queryKey: issueKeys.costs(epoch), queryFn: () => request<Costs>(`${V}/costs`), staleTime: 0, retry: false });
}

export const useAbout = () => useQuery({ queryKey: issueKeys.about, queryFn: () => request<About | ReadAbout>(`${V}/about`), staleTime: 60_000 });
export const useIssues = () => useQuery({ queryKey: issueKeys.list, queryFn: () => request<{ issues: (Row | BrokenRow)[] }>(V), staleTime: 0, select: (d) => d.issues });
export const usePeriods = (kind: Kind, enabled: boolean) =>
  useQuery({ queryKey: issueKeys.periods(kind), queryFn: () => request<{ periods: PeriodRow[] }>(`${V}/periods?kind=${kind}`), enabled, staleTime: 0, select: (d) => d.periods });
export const useIssue = (id: string, edition: number | null) =>
  useQuery({ queryKey: issueKeys.one(id, edition), queryFn: () => request<Issue>(withEdition(at(id), edition)), enabled: id !== "", staleTime: 0 });

const ACTIVE: Job["status"][] = ["running", "stopping"];
export const isActive = (job: Job | null | undefined): boolean => !!job && ACTIVE.includes(job.status);
interface Progress {
  version?: number;
  job: Job | null;
  /** 든 비용이 많으면 서버가 주는 한 줄 */
  cost_notice?: string;
}
export const POLL_MS = 2_000;

/** 일이 도는 동안만 2초마다. 저장 번호가 오르거나 일이 끝나면 호를 새로 읽는다 */
export function useProgress(issue: MakeIssue): { job: Job | null; costNotice: string } {
  const qc = useQueryClient();
  const { id, version } = issue;
  const q = useQuery({
    queryKey: issueKeys.progress(id),
    queryFn: () => request<Progress>(`${at(id)}/progress`),
    staleTime: 0,
    refetchInterval: (query) => (isActive(query.state.data?.job) ? POLL_MS : false),
  });
  const newest = q.data?.version ?? 0;
  const running = isActive(q.data?.job);
  const was = React.useRef(running);
  React.useEffect(() => {
    const ended = was.current && !running;
    was.current = running;
    if (newest > version || ended) void qc.invalidateQueries({ queryKey: issueKeys.one(id, null) });
    if (ended) void qc.invalidateQueries({ queryKey: issueKeys.studies(id) });
  }, [qc, id, newest, version, running]);
  // 일이 도는 동안에는 이쪽이, 끝난 뒤에는 새로 읽은 호가 가장 새것이다
  return { job: q.data ? q.data.job : issue.job, costNotice: (running && q.data?.cost_notice) || issue.cost.notice };
}

function refresh(qc: QueryClient, id: string) {
  void qc.invalidateQueries({ queryKey: issueKeys.one(id, null) });
  void qc.invalidateQueries({ queryKey: issueKeys.progress(id) });
}

/** 이 창의 저장은 호마다 한 줄로 선다. 뒤에 선 것은 앞 저장이 올린 번호로 보낸다 — 제 저장끼리 부딪혀 거절되지 않게.
 *  남의 저장이 끼면 번호가 이어지지 않아 서버가 거절한다. */
interface Line {
  last: Promise<unknown>;
  /** 내 저장이 올린 번호 — 전 → 뒤 */
  raised: Map<number, number>;
}
const lines = new WeakMap<QueryClient, Map<string, Line>>();
function lineOf(qc: QueryClient, id: string): Line {
  const all = lines.get(qc) ?? new Map<string, Line>();
  lines.set(qc, all);
  const line = all.get(id) ?? { last: Promise.resolve(), raised: new Map<number, number>() };
  all.set(id, line);
  return line;
}

/** 저장의 답을 이만큼만 기다린다 — 끝내 없으면 뒤에 선 저장까지 멈춘다. 확정은 쪽을 두 번 찍느라 더 걸린다 */
export const SAVE_MS = 30_000;
const FIX_MS = 180_000;
/** 답이 없어 그만둔 저장. 스스로 다시 보내지 않는다. 서버에는 닿았을 수 있어 호를 새로 읽는다 */
export class NoAnswer extends Error {}
async function answered<T>(send: (signal: AbortSignal) => Promise<T>, limit: number): Promise<T> {
  const stop = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_, no) => {
    timer = setTimeout(() => {
      no(new NoAnswer());
      stop.abort();
    }, limit);
  });
  try {
    return await Promise.race([send(stop.signal), late]);
  } finally {
    clearTimeout(timer);
  }
}

/** 응답의 호를 화면에 바로 반영한다. 그사이 바뀌었거나 남이 확정해 거절되면 새로 읽는다 */
function useChange<A extends { base_version: number }>(id: string, send: (args: A, signal: AbortSignal) => Promise<MakeIssue>, { mutationKey, limit = SAVE_MS }: { mutationKey?: readonly string[]; limit?: number } = {}) {
  const qc = useQueryClient();
  return useMutation({
    ...(mutationKey && { mutationKey }),
    mutationFn: (args: A) => {
      const line = lineOf(qc, id);
      const run = async () => {
        let base_version = args.base_version;
        while (line.raised.has(base_version)) base_version = line.raised.get(base_version)!;
        const out = await answered((signal) => send({ ...args, base_version }, signal), limit);
        if (out.version > base_version) line.raised.set(base_version, out.version);
        return out;
      };
      const mine = line.last.then(run, run);
      line.last = mine;
      return mine;
    },
    onSuccess: (out) => {
      qc.setQueryData(issueKeys.one(id, null), out);
      void qc.invalidateQueries({ queryKey: issueKeys.list });
    },
    onError: (e) => {
      if (e instanceof NoAnswer || (isApiError(e) && (e.status === 409 || codeOf(e) === "fixed"))) refresh(qc, id);
    },
  });
}
const put = (id: string, what: string, body: object, signal: AbortSignal) => request<MakeIssue>(`${at(id)}/${what}`, { method: "PUT", body, signal });

export const usePicks = (id: string) => useChange(id, (b: { base_version: number; picks: string[]; lead: string }, signal) => put(id, "picks", b, signal));
export const useWeeks = (id: string) => useChange(id, (b: { base_version: number; weeks: Pick<Week, "start" | "choice">[] }, signal) => put(id, "weeks", b, signal));
export const useKeepWeeks = (id: string) => useChange(id, (b: { base_version: number; issues: string[] }, signal) => put(id, "weeks/kept", b, signal));
export const usePutBack = (id: string) => useChange(id, (b: { base_version: number; piece: string }, signal) => put(id, "lowered", b, signal));
export const usePlan = (id: string) => useChange(id, (b: { base_version: number; picks: string[]; topic: string }, signal) => put(id, "plan", b, signal));
export const useCover = (id: string) => useChange(id, (b: CoverChange & { base_version: number }, signal) => put(id, "cover", b, signal));
export const useContent = (id: string) => useChange(id, (b: { base_version: number; content: Content }, signal) => put(id, "content", b, signal));
export const useProposal = (id: string) => useChange(id, (b: { base_version: number; slot: string; checked: boolean }, signal) => put(id, "proposals", b, signal));
export const useDropItem = (id: string) =>
  useChange(id, ({ item, base_version }: { item: string; base_version: number }, signal) =>
    request<MakeIssue>(`${at(id)}/items/${encodeURIComponent(item)}?base_version=${base_version}`, { method: "DELETE", signal }),
  );
export const useRetitle = (id: string) =>
  useChange(id, ({ item, ...body }: { item: string; base_version: number; title: string }, signal) => request<MakeIssue>(`${at(id)}/items/${encodeURIComponent(item)}`, { method: "PUT", body, signal }));
export const useCompared = (id: string) => useChange(id, (b: { base_version: number; keys: string[]; checked: boolean }, signal) => put(id, "compared", b, signal));
export const useNotName = (id: string) => useChange(id, (b: { base_version: number; key: string; checked: boolean }, signal) => put(id, "names", b, signal));
export const useLayout = (id: string) => useChange(id, (b: { base_version: number; layout: MakeIssue["layout"] }, signal) => put(id, "layout", b, signal));
/** 소식의 분야를 옮긴다 — 꼬리표와 관련 분야는 그대로 보내야 남는다 */
export const useItemField = (id: string) =>
  useChange(id, ({ item, ...body }: { item: string; base_version: number; field: string; tags: string[]; related: string[] }, signal) => put(id, `items/${encodeURIComponent(item)}/field`, body, signal));
export const useAsOf = (id: string) => useChange(id, (b: { base_version: number; on: boolean }, signal) => put(id, "as-of", b, signal));
/** 대표 소식이나 글이 바뀌면 걸리는 점도 달라진다 — 저장할 때마다 새로 읽는다 */
export const useStudies = (issue: MakeIssue) =>
  useQuery({ queryKey: [...issueKeys.studies(issue.id), issue.version], queryFn: () => request<StudyWork>(`${at(issue.id)}/studies`), staleTime: 0, placeholderData: (old) => old });
export function usePickStudies(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { slot: string; picks: string[] }) => request<StudyWork>(`${at(id)}/studies`, { method: "PUT", body }),
    onSuccess: (out) => qc.setQueriesData<StudyWork>({ queryKey: issueKeys.studies(id) }, out),
    onError: () => void qc.invalidateQueries({ queryKey: issueKeys.studies(id) }),
  });
}
export const usePickImplied = (id: string) => useChange(id, (b: { base_version: number; picks: string[] }, signal) => put(id, "implied", b, signal));
const fixKey = (id: string) => ["periodicals", "fix", id] as const;
export const useFix = (id: string) => useChange(id, (body: { base_version: number }, signal) => request<MakeIssue>(`${at(id)}/fix`, { method: "POST", body, signal }), { mutationKey: fixKey(id), limit: FIX_MS });
/** 확정하는 중 — 끝나면 이 화면이 읽기로 바뀐다. 그동안 쓴 글은 갈 곳이 없어 칸을 잠근다 */
export const useFixing = (id: string): boolean => useIsMutating({ mutationKey: fixKey(id) }) > 0;
export const useReopen = (id: string) => useChange(id, (body: { base_version: number }, signal) => request<MakeIssue>(`${at(id)}/reopen`, { method: "POST", body, signal }));

export interface Scheduled {
  kind: Kind;
  label: string;
  enabled: boolean;
  next_at: string | null;
  last: { issue: string; label: string; at: string; result: string; result_label: string; /** 끝내지 못한 까닭 — 없으면 빈칸 */ why: string; cost_usd: number } | null;
  /** 끝내 시작하지 못한 차례 */
  missed: { label: string; text: string } | null;
}
export const useSchedule = () => useQuery({ queryKey: issueKeys.schedule, queryFn: () => request<{ kinds: Scheduled[] }>(`${V}/schedule`), staleTime: 0 });
export function useNotify() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (on: boolean) => request<unknown>(`${V}/notify`, { method: "PUT", body: { on } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: issueKeys.about }),
  });
}

export interface Checked {
  problems: Problem[];
  advice: string[];
}
export const useCheck = (id: string) => useMutation({ mutationFn: () => request<Checked>(`${at(id)}/check`, { method: "POST" }) });

export function useOpenIssue() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { kind: Kind; day: string }) => request<MakeIssue>(V, { method: "POST", body }),
    onSuccess: (out) => {
      qc.setQueryData(issueKeys.one(out.id, null), out);
      void qc.invalidateQueries({ queryKey: issueKeys.list });
      void qc.invalidateQueries({ queryKey: issueKeys.periods(out.kind) });
    },
  });
}

/** 직접 넣기 — 요약을 기다린다(취소할 수 있다). 거절되거나 취소해도 서버가 이미 담았을 수 있어 새로 읽는다 */
export type Entered = MakeIssue & { entered: string; notices: string[] };
export function useEnter(id: string) {
  const qc = useQueryClient();
  return async (body: Entry & { base_version: number; replace: boolean }, signal: AbortSignal) => {
    try {
      const { entered, notices, ...issue } = await request<Entered>(`${at(id)}/ai/items`, { method: "POST", body, signal });
      qc.setQueryData(issueKeys.one(id, null), issue);
      return { entered, notices };
    } catch (e) {
      refresh(qc, id);
      throw e;
    }
  };
}

/** 뒤에서 도는 일 — 시작하면 바로 돌아오고 진행은 `useProgress` 가 읽는다 */
export type JobAction =
  | { do: "studies"; slot?: string; topic?: string; ko?: string[]; en?: string[] }
  | { do: "study-text"; slot?: string; replace?: boolean }
  | { do: "find"; more?: boolean } | { do: "write"; replace?: boolean; fill?: boolean } | { do: "plan" | "topics" | "cover" | "compare" | "implied" | "stop" };
export function useJobAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ do: what, ...body }: JobAction) => request<Progress>(what === "stop" ? `${at(id)}/stop` : `${at(id)}/ai/${what}`, { method: "POST", body }),
    onSuccess: (out) => {
      qc.setQueryData<Progress>(issueKeys.progress(id), (old) => ({ ...old, ...out }));
      void qc.invalidateQueries({ queryKey: issueKeys.progress(id) });
    },
    onError: (e) => {
      if (isApiError(e) && e.status === 409) refresh(qc, id);
    },
  });
}

/** 거절에 함께 온 까닭들 */
export const problemsOf = (e: unknown): Problem[] => (isApiError(e) ? ((e.problem.problems ?? []) as Problem[]) : []);
/** 거절의 말 — 물음에 그대로 쓴다 */
export const problemText = (e: unknown): string => (isApiError(e) ? (e.problem.detail ?? "") : "");
export const codeOf = (e: unknown): string => (isApiError(e) ? (e.problem.code ?? "") : "");
