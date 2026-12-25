/** 연구계획서·평가 기준 자가 점검 화면의 순수 규칙 (ADR 0095) — 시험이 이 함수들을 바로 본다.
 *  계산은 서버 도메인 규칙(`domain/rules/plan_budget`)이 한다 — 화면은 입력 모양만 만든다. */
import { openDocs } from "@/lib/lockedDoc";
import type { ProjectRef } from "@/app/feature";
import type { BudgetInput, FormSectionOut, FormValues, TableRow } from "./api";

export const PLAN_KIND = "research_plan";
export const SELF_EVAL_KIND = "plan_self_eval";
export const PLAN_FORM = "bylaw_annex03";

/** 서명·날인·제출자·중복성 표시(서명하는 칸) — 앱은 늘 비운다(서버 `rules/plans.SIGN_KEYS` 와 같다) */
export const SIGN_KEYS = ["overlap_status", "submitter_affiliation", "submitter_name", "seal"];
/** 유사과제 엔진 결과로 앱이 채우는 칸 — 화면에서 고치지 않는다 */
export const APP_KEYS = ["prior_research", "overlap_reason"];
/** 연구개발비 칸 — 아래 표의 입력에서 서버가 늘 다시 계산한다 */
export const BUDGET_KEYS = [
  "budget_total",
  "budget_year",
  "cost_period",
  "cost_labor_internal",
  "cost_labor_external",
  "cost_equipment",
  "cost_activity",
  "cost_commissioned",
  "cost_indirect",
];
/** 화면에서 체크로 고치는 칸 — 실용화방안 가~차 (ADR 0123) */
export const CHECK_KEYS = ["utilization_methods"];
/** 화면에서 행 단위로 고치는 표 (정해진 행이 있는 공정표는 한글 파일에서 고친다) */
export const ROW_TABLES = ["yearly_goals", "staff", "schedule"];

export const ACTIVITY_ROWS: { key: string; title: string }[] = [
  { key: "domestic_travel", title: "국내여비" },
  { key: "conference", title: "학회참가비" },
  { key: "printing", title: "인쇄비" },
  { key: "advisory", title: "외부전문가자문" },
];
export const NONE_LABELS: Record<string, string> = {
  internal: "내부인건비",
  external: "외부인건비",
  equipment: "연구시설·장비·재료비",
  activity: "연구활동비",
  commissioned: "위탁연구비",
  indirect: "과학문화활동비",
};

/** 열 수 있는 문서만 — 잠긴 문서(ADR 0108)는 이어 쓰기·자가 점검의 대상이 아니다 */
function docsOf(project: ProjectRef) {
  return openDocs(project.documents);
}

/** 과제 폴더의 앱 제안서 — 이어 쓰기의 대상 */
export function proposalRunId(project: ProjectRef): string | null {
  const doc = docsOf(project).find(
    (d) => d.kind === "proposal" && (d.source ?? "run") === "run",
  );
  return doc ? doc.doc_id : null;
}

/** 과제 폴더의 가장 최근 연구계획서 */
export function latestPlanId(project: ProjectRef): string | null {
  const plans = docsOf(project)
    .filter((d) => d.kind === PLAN_KIND)
    .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""));
  return plans[0]?.doc_id ?? null;
}

export const hasProposal = (p: ProjectRef) => proposalRunId(p) !== null;
export const hasPlan = (p: ProjectRef) => latestPlanId(p) !== null;

export function startPath(project: ProjectRef): string {
  const run = proposalRunId(project);
  const q = new URLSearchParams({ project: project.id, ...(run ? { run } : {}) });
  return `/plans/new?${q.toString()}`;
}

export function selfEvalPath(project: ProjectRef): string {
  return `/plans/${encodeURIComponent(latestPlanId(project) ?? "")}/self-eval`;
}

/** 화면에서 고칠 수 있는 글 칸 — 서명·앱·연구개발비 칸은 뺀다 */
export function editableSections(sections: FormSectionOut[]): FormSectionOut[] {
  const fixed = new Set([...SIGN_KEYS, ...APP_KEYS, ...BUDGET_KEYS]);
  return sections.filter(
    (s) => !fixed.has(s.key) && (s.kind === "text" || s.kind === "paragraphs"),
  );
}

export function toText(value: unknown): string {
  if (Array.isArray(value)) return value.filter((v) => typeof v === "string").join("\n");
  return typeof value === "string" ? value : "";
}

/** 체크 칸의 값 — 글 목록이 아니면 빈 목록 */
export function toKeys(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/** 체크를 켜고 끈다 — 저장하는 순서는 늘 양식의 순서, 양식에 없는 값은 뒤에 그대로 */
export function toggleKey(section: FormSectionOut, value: string[], key: string): string[] {
  const next = new Set(value.includes(key) ? value.filter((v) => v !== key) : [...value, key]);
  const order = (section.options ?? []).map((o) => o.key);
  return [...order.filter((k) => next.has(k)), ...value.filter((k) => next.has(k) && !order.includes(k))];
}

export function toValue(kind: FormSectionOut["kind"], text: string): string | string[] {
  if (kind === "paragraphs") {
    return text
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return text.trim();
}

/** 글 칸 고침과 표 고침을 반영한 서식 값 (서버가 다시 서식 모양으로 맞춘다) */
export function mergeValues(
  values: FormValues,
  sections: FormSectionOut[],
  edits: Record<string, string>,
  tables: Record<string, TableRow[]>,
  checks: Record<string, string[]> = {},
): FormValues {
  const next: FormValues = { ...values };
  for (const s of editableSections(sections)) {
    if (s.key in edits) next[s.key] = toValue(s.kind, edits[s.key] ?? "");
  }
  for (const [key, keys] of Object.entries(checks)) next[key] = keys;
  for (const [key, rows] of Object.entries(tables)) {
    next[key] = rows
      .map((r) => Object.fromEntries(Object.entries(r).filter(([, v]) => v.trim() !== "")))
      .filter((r) => Object.keys(r).length > 0);
  }
  return next;
}

export function emptyBudget(): BudgetInput {
  return {
    months: "",
    internal: [],
    external: [],
    equipment: [],
    activity: {},
    commissioned: [],
    indirect: [],
    none: [],
    single_year: null,
  };
}

/** 저장된 입력(없으면 빈 입력) — 모르는 칸은 버린다 */
export function budgetOf(raw: unknown): BudgetInput {
  const base = emptyBudget();
  if (!raw || typeof raw !== "object") return base;
  const r = raw as Partial<BudgetInput>;
  return {
    months: typeof r.months === "string" ? r.months : "",
    internal: Array.isArray(r.internal) ? r.internal : [],
    external: Array.isArray(r.external) ? r.external : [],
    equipment: Array.isArray(r.equipment) ? r.equipment : [],
    activity: r.activity && typeof r.activity === "object" ? r.activity : {},
    commissioned: Array.isArray(r.commissioned) ? r.commissioned : [],
    indirect: Array.isArray(r.indirect) ? r.indirect : [],
    none: Array.isArray(r.none) ? r.none : [],
    single_year: typeof r.single_year === "boolean" ? r.single_year : null,
  };
}

/** 천원 금액 — 빈칸은 "빈칸"(0 으로 보이지 않는다) */
export function money(amount: number | null | undefined): string {
  return amount === null || amount === undefined ? "빈칸" : `${amount.toLocaleString("ko-KR")}천원`;
}

/** 참고 합계 문구 — 10개 항목이 모두 점수가 있을 때만 합계 */
export function referenceTotal(total: number | null, scored: number, items = 10): string {
  if (total !== null) return `참고 합계 ${total}점 / 100점`;
  return `참고 합계 없음 — 점수가 있는 항목 ${scored}개 / ${items}개`;
}
