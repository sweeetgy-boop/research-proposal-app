/** "예상 연구비(안)" 화면의 순수 규칙 (ADR 0115) — 시험이 이 함수들을 바로 본다.
 *  계산은 서버 도메인 규칙이 한다(`domain/rules/budget_estimate`) — 화면은 입력 모양만 만들고 서버가 준 글을 그대로 보인다. */
import type { DocRef, ProjectRef } from "@/app/feature";
import { openDocs } from "@/lib/lockedDoc";
import type { BudgetInput, ListName, Problem, Row } from "./api";

export const DOC_KIND = "budget_estimate";
export const DOC_LABEL = "연구개발비 산출내역(안)";
export const SHOWN_NAME = "예상 연구비(안)";
/** 입력을 멈춘 뒤 계산을 부르기까지(ms) — 치는 동안에는 부르지 않는다 */
export const COMPUTE_DELAY_MS = 600;

export const LIST_NAMES: ListName[] = ["internal", "external", "equipment", "commissioned", "indirect"];

export function emptyBudget(): BudgetInput {
  return { months: "", internal: [], external: [], equipment: [], activity: {}, commissioned: [], indirect: [], none: [], single_year: null };
}

function rows(value: unknown): Row[] {
  return Array.isArray(value) ? value.filter((r): r is Row => !!r && typeof r === "object" && !Array.isArray(r)) : [];
}

/** 서버가 준 입력(없으면 빈 입력) — 모양이 다른 값은 버린다. 빈 칸은 빈 글자 그대로(0 으로 바꾸지 않는다) */
export function budgetOf(raw: unknown): BudgetInput {
  const base = emptyBudget();
  if (!raw || typeof raw !== "object") return base;
  const r = raw as Partial<Record<keyof BudgetInput, unknown>>;
  const activity = r.activity && typeof r.activity === "object" && !Array.isArray(r.activity) ? (r.activity as Record<string, Row>) : {};
  return {
    months: typeof r.months === "string" ? r.months : "",
    internal: rows(r.internal),
    external: rows(r.external),
    equipment: rows(r.equipment),
    activity,
    commissioned: rows(r.commissioned),
    indirect: rows(r.indirect),
    none: Array.isArray(r.none) ? r.none.filter((k): k is string => typeof k === "string") : [],
    single_year: null,
  };
}

/** 한 줄의 한 칸을 고친 입력 */
export function setCell(value: BudgetInput, list: ListName, index: number, key: string, text: string): BudgetInput {
  return { ...value, [list]: value[list].map((row, i) => (i === index ? { ...row, [key]: text } : row)) };
}

export function addRow(value: BudgetInput, list: ListName): BudgetInput {
  return { ...value, [list]: [...value[list], {}] };
}

export function removeRow(value: BudgetInput, list: ListName, index: number): BudgetInput {
  return { ...value, [list]: value[list].filter((_, i) => i !== index) };
}

export function setActivity(value: BudgetInput, key: string, cell: string, text: string): BudgetInput {
  return { ...value, activity: { ...value.activity, [key]: { ...(value.activity[key] ?? {}), [cell]: text } } };
}

/** '해당 없음' — 고르면 그 비목은 0 으로 센다(빈칸과 다르다) */
export function toggleNone(value: BudgetInput, name: string, on: boolean): BudgetInput {
  const none = on ? [...new Set([...value.none, name])] : value.none.filter((k) => k !== name);
  return { ...value, none };
}

/** 그 칸에 걸린 계산 문제의 글(없으면 빈 값) — 위치는 "묶음.줄.칸" */
export function problemAt(problems: Problem[], field: string): string {
  return problems.find((p) => p.field === field)?.message ?? "";
}

/** 그 줄에 걸린 문제의 글들(겹치는 글은 한 번) */
export function rowProblems(problems: Problem[], prefix: string): string[] {
  return [...new Set(problems.filter((p) => p.field.startsWith(`${prefix}.`)).map((p) => p.message))];
}

/** 줄 금액 — 모르면 "—"(0 으로 보이지 않는다) */
export function money(amount: number | null | undefined): string {
  return amount === null || amount === undefined ? "—" : `${amount.toLocaleString("ko-KR")}천원`;
}

/** 과제 폴더의 앱 제안서들 — 잠긴 문서는 뺀다 */
export function proposals(project: ProjectRef): DocRef[] {
  return openDocs(project.documents).filter((d) => d.kind === "proposal" && (d.source ?? "run") === "run");
}

export const editorPath = (docId: string) => `/budget/${encodeURIComponent(docId)}`;

/** 견주기 위한 입력 — 빈 칸은 없는 칸과 같고(서버는 빈 칸을 ""로 채워 돌려준다) 칸·'해당 없음'의 순서는 보지 않는다.
 *  빈 줄은 줄로 센다(더한 줄은 고침이다). */
function comparable(value: BudgetInput): string {
  const cells = (row: Row) =>
    Object.entries(row)
      .filter(([, text]) => !!text)
      .sort(([a], [b]) => (a < b ? -1 : 1));
  const input = budgetOf(value);
  const activity = Object.entries(input.activity)
    .map(([key, row]) => [key, cells(row)] as const)
    .filter(([, row]) => row.length > 0)
    .sort(([a], [b]) => (a < b ? -1 : 1));
  return JSON.stringify([input.months, LIST_NAMES.map((n) => input[n].map(cells)), activity, [...input.none].sort()]);
}

/** 저장하는 값 — 공유받은 사람의 응답에는 입력만 있다 */
type SavedValues = { input: BudgetInput; body_basis?: string; account?: string; attach?: boolean };

/** 저장하지 않은 고침이 있는가 — 서버가 준 값과 지금 화면의 값을 견준다 */
export function isDirty(saved: SavedValues, now: SavedValues): boolean {
  return (
    saved.body_basis !== now.body_basis ||
    saved.account !== now.account ||
    saved.attach !== now.attach ||
    comparable(saved.input) !== comparable(now.input)
  );
}
