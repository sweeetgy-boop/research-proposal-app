/** ② 유사과제 흐름(레인 A, 2026-10-28) 손으로 적은 API 타입 — entrypoints/views.py 를 따른다.
 *  요청 본문의 새 칸(similar_choices·method·scope·idea_versions)은 openapi.json 재생성 전이라 여기서 넓힌다. */
import type { ComparisonOut, Differentiation, OverlapAlert, PrecheckOut, ProposalRequest, Recommendation, Recommendations } from "./types";

export type SimilarChoiceValue = "similar" | "unrelated";
/** 선택의 출처 (ADR 0056) — user: 제안자가 직접 바꾼 값(AI 기본 선택과 다른 값, 또는 기본 선택이 없는 행에서 고른 값),
 *  ai_prefill: 화면이 미리 고른 AI 기본 선택이 그대로 남은 값. 선택 기록에만 쓰이고 판정·차단·건수에는 쓰이지 않는다. */
export type ChoiceSource = "user" | "ai_prefill";
export interface SimilarChoice {
  doc_id: string;
  choice: SimilarChoiceValue;
  /** 요청에서 빠지면 서버는 user 로 본다. 서버의 default_choices 에는 없다 */
  source?: ChoiceSource;
}

/** 과제안 다섯 칸 — ProposalRequest 필드 이름 */
export type PlanField = "title_hint" | "goal" | "method" | "scope" | "differentiation";
export type IdeaVersionKind = "original" | "card" | "edited";
export interface IdeaVersion {
  kind: IdeaVersionKind;
  fields: Partial<Record<PlanField, string>>;
  card_index?: number | null;
  note?: string;
  at?: string;
}

/** ② 이후 들고 다니는 입력 — 서버는 ProposalRequest·RunIn 으로 읽는다(모르는 칸은 무시). */
/** ② 에서 제안자가 고친 검색어 (ADR 0082) — 국문·영문 각 5개까지. 없으면 앱이 뽑은 검색어 */
export interface SearchTermsInput {
  ko: string[];
  en: string[];
}

/** ② 검색어 칩 — 지금 쓰인 검색어와 출처(auto 앱이 뽑음 · user 직접 넣음), 앱이 덧붙인 넓힌 검색어 */
export interface SearchTermsView {
  edited: boolean;
  /** 모델이 제때 답하지 못해 규칙으로 뽑은 단순한 검색어다 (ADR 0083) — 화면이 고쳐 보라고 알린다 */
  simple?: boolean;
  /** 자동 검색어를 만든 쪽 (ADR 0085) — ai(외부 모델) · local(외부 모델이 늦거나 실패해 로컬 모델) · rule(둘 다 실패해 규칙). 옛 서버는 없음 = ai */
  source?: "ai" | "local" | "rule" | string;
  ko: { text: string; origin: "auto" | "user" | string }[];
  en: { text: string; origin: "auto" | "user" | string }[];
  auto: SearchTermsInput;
  widened: string[];
  limit: number;
  max_chars: number;
  /** 외부 자료원에 보내는 검색어 수(앞에서부터) */
  sent: number;
}

export type PrecheckRequest = ProposalRequest & {
  method?: string;
  scope?: string;
  similar_choices?: SimilarChoice[];
  /** POST /v1/runs 의 RunIn.idea_versions — 입력에 실어 보낸다(다른 경로는 무시) */
  idea_versions?: IdeaVersion[];
};

export type SameVerdict = "same" | "partial" | "different";

export interface PrecheckAlert extends OverlapAlert {
  rerank_score?: number | null;
  rule_blocking?: boolean | null;
  judgment?: SameVerdict | null;
  judgment_label?: string | null;
  judgment_reason?: string;
  judged_by?: "argon" | "local" | "rule" | null;
  judged_by_label?: string | null;
  merged_ids?: string[];
  choice?: SimilarChoiceValue | null;
  /** ② v3 (ADR 0039) 판정 칸 — 같다→차단·일부 겹침→근접·다르다→관련 낮음. AI 판정 전엔 규칙 기준 */
  level?: JudgmentLevel;
  level_label?: string;
  level_basis?: "ai" | "rule";
  level_basis_label?: string;
  /** 관련도 — reranker 점수의 쉬운 말(높음·보통·낮음). 없으면 null */
  relevance?: "high" | "mid" | "low" | null;
  relevance_label?: string | null;
  /** 표시 범위 (ADR 0081) — 관련도 점수·겹친 핵심어가 모두 낮아 기본 목록에서 접는 행. 차단·판정과 무관 */
  fold?: boolean;
  /** 이 행이 왜 나왔는지 한 줄 (겹친 핵심어 또는 "겹친 핵심어 없음 — …") — 텍스트로만 그린다 */
  why?: string;
  /** 겹친 핵심어가 든 문서 문장 (수집 문서 글 — 비신뢰) */
  match?: string;
  /** 실시간 검색의 넓힌 검색어로 들어온 자료 (ADR 0080) */
  widened?: boolean;
  /** 고친 검색어 목록에는 없지만 확인이 필요해 남긴 행 (ADR 0082) — 차단은 검색어와 무관하다 */
  pinned?: boolean;
  /** 자료원 이름 (사내 과제 현황·알리오 공시 연구보고서 …) */
  source_label?: string;
  /** 같은 연작 묶음 (ADR 0043) — 제목이 연도·차수만 다른 과제를 한 줄로. 판이 하나면 null */
  series?: SeriesView | null;
}

/** 연작 한 판의 문서 하나 (같은 보고서가 사내 과제·알리오·공사 홈페이지에 함께 있을 때) */
export interface SeriesMemberRef {
  doc_id: string;
  title: string;
  source: string;
  source_label: string;
  url: string | null;
}

/** 연작의 한 판 — 연도별 목록의 한 줄. doc_id 는 근거 패널용(화면에 보이지 않는다) */
export interface SeriesMember {
  title: string;
  year: number | null;
  doc_id: string;
  source: string;
  /** "사내 과제 · 알리오 공시" — 같은 판이 실린 자료원 */
  source_label: string;
  url: string | null;
  summary: string | null;
  refs: SeriesMemberRef[];
}

/** ② 같은 연작 묶음 — display = "광역철도 수송수요 예측(연작 7건)" */
export interface SeriesView {
  label: string;
  count: number;
  display: string;
  /** 연도 순 */
  members: SeriesMember[];
}

export type JudgmentLevel = "blocking" | "near" | "low";

export interface JudgmentInfo {
  /** pending = 표 먼저 — AI 판정은 POST /v1/precheck/judgment 가 이어서 (ADR 0039) */
  status: "ai" | "rule_fallback" | "off" | "no_candidates" | "pending";
  judged_by: string | null;
  judged_by_label: string | null;
  message: string;
  /** AI 가 대기 상한 안에 답하지 않아 로컬·규칙으로 넘어갔다 (ADR 0089) */
  stalled?: boolean;
  retry_available: boolean;
  candidates: number;
  provider: string | null;
  model: string | null;
  calls: number;
}

export interface PlanRecommendationRef {
  doc_id: string;
  title: string;
  source_label: string;
}

export interface PlanRecommendation extends Recommendation {
  goal?: string;
  method?: string;
  scope?: string;
  /** 근거 과제·자료 — 제목·자료원 (화면에 내부 번호를 보이지 않는다) */
  refs?: PlanRecommendationRef[];
  /** 카드 겹침 재판정 (ADR 0039) — "같다" 로 판정된 가까운 과제 제목 1~2건과 한 줄 겹치는 점 */
  overlap_titles?: string[];
  /** 이 안을 고르면 생성 때 확인이 필요한 기존 과제 제목 1~2건(서버가 생성 게이트와 같은 판정으로 미리 본다, ADR 0076). 비면 없음 */
  gate_titles?: string[];
  overlap_reason?: string;
  overlap_by?: "argon" | "local" | "rule" | null;
  overlap_by_label?: string | null;
  /** 겹쳐서 겹치는 부분을 피해 한 번 다시 받은 안 */
  regenerated?: boolean;
  /** 차별성 판단 (판단) */
  difference?: "high" | "mid" | "low" | null;
  difference_label?: string | null;
  /** [더 만들기] 로 보탠 안 */
  added?: boolean;
}

export interface PlanRecommendations extends Omit<Recommendations, "recommendations" | "discarded"> {
  recommendations: PlanRecommendation[];
  discarded: { title?: string; reason?: string; reason_label?: string }[];
  skipped_label?: string | null;
  regenerated?: boolean;
  similar_doc_ids?: string[];
  overlap_checked?: boolean;
  overlap_regenerated?: number;
  /** POST /v1/precheck/recommendations/more — 이번에 보탠 수와 0건이면 사유 */
  added?: number;
  added_reason?: string | null;
  /** ADR 0053 — 유사함 0건 + 추천 0건이라 '새 영역' 지시로 1회 다시 받았다 */
  retry_used?: boolean;
  /** 추천 0건 안내: "reference" = ② 관련 연구에서 참고 논문을 골라 [과제안 다시 만들기] */
  hint?: "reference" | null;
  /** 입력으로 쓴 참고 논문 doc_id (② 관련 연구에서 고른 것) */
  reference_doc_ids?: string[];
}

export interface PlanDifferentiation extends Differentiation {
  skipped_label?: string | null;
}

export interface PrecheckFlowOut extends Omit<PrecheckOut, "alerts" | "recommendations" | "differentiation"> {
  alerts: PrecheckAlert[];
  recommendations?: PlanRecommendations;
  differentiation?: PlanDifferentiation;
  judgment?: JudgmentInfo;
  core_keywords?: string[];
  keyword_origin?: string;
  /** ② 검색어 칩 (ADR 0082) */
  search_terms?: SearchTermsView;
  released?: boolean;
  released_note?: string | null;
  gate_reason?: string | null;
  similar_count?: number;
  llm_budget_exhausted?: boolean;
  /** AI 가 "다르다" 로 본 행 — 선택이 없는 행에만 [관련 없음] 을 미리 고른다 */
  default_choices?: SimilarChoice[];
}

export interface ComparisonFlow {
  aspects: { key: string; label: string }[];
  proposal: ComparisonOut["comparison"]["proposal"];
  projects: ComparisonOut["comparison"]["projects"];
  empty_reason?: string | null;
  proposal_source?: "input" | "draft";
  extraction?: "ai" | "rule";
  extraction_by?: string | null;
  extraction_label?: string;
}

export interface ComparisonFlowOut {
  notice: string;
  comparison: ComparisonFlow;
}

/** POST /v1/precheck/plan/polish */
export interface PolishOut {
  notice: string;
  field: PlanField;
  text: string;
  changed: boolean;
  by: string | null;
  by_label: string | null;
  reason: string | null;
}

export const PLAN_FIELDS: { key: PlanField; label: string; short?: boolean }[] = [
  { key: "title_hint", label: "과제명(가제)", short: true },
  { key: "goal", label: "연구목표" },
  { key: "method", label: "연구방법" },
  { key: "scope", label: "적용범위", short: true },
  { key: "differentiation", label: "기존 과제 대비 차이" },
];
