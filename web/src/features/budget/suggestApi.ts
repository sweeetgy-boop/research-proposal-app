/** AI 품목·산출근거 제안과 산출근거 도움말 (ADR 0119) — 모양과 순수 규칙.
 *  제안에는 금액·단가·수량 칸이 없다. [넣기]는 품목 이름과 문구만 새 줄에 옮기고 수량·단가·금액은 빈칸으로 둔다. */
import { request } from "@/api/client";
import type { BudgetConfig, BudgetInput, ListName, Row } from "./api";
import { setActivity } from "./model";

export interface HelpSource { title: string; notice_no: string; effective_label: string; checked_label: string; url: string }
export interface BudgetHelp {
  sources: HelpSource[];
  note: string;
  tips: { key: string; name: string; lines: { text: string; article: string }[] }[];
}

export interface Suggestion {
  id: string;
  category: string;
  category_name: string;
  name: string;
  basis: string;
  evidence: { key: string; title: string }[];
}
export interface SuggestAnswer {
  suggestions: Suggestion[];
  dropped: Record<string, number>;
  dropped_notices: string[];
  notice: string;
  failed: boolean;
}

export const suggestItems = (docId: string, budget: BudgetInput, signal?: AbortSignal) =>
  request<SuggestAnswer>(`/v1/budget/${encodeURIComponent(docId)}/ai/suggest`, { method: "POST", body: { budget }, ...(signal ? { signal } : {}) });

/** http·https 주소만 링크로 만든다 */
export const safeLink = (url: string) => (/^https?:\/\//i.test(url) ? url : "");

/** 품목 이름·문구가 들어가는 칸 — 표마다 */
const CELLS: Partial<Record<ListName, { name: string; basis: string }>> = {
  equipment: { name: "item", basis: "note" },
  commissioned: { name: "task", basis: "note" },
  indirect: { name: "item", basis: "basis" },
};

type Place = { kind: "list"; list: ListName; cells: { name: string; basis: string } } | { kind: "activity" } | null;

function placeOf(config: BudgetConfig, category: string): Place {
  if (config.activity_rows.some((r) => r.key === category)) return { kind: "activity" };
  const list = config.categories.find((c) => c.key === category)?.input as ListName | undefined;
  const cells = list && CELLS[list];
  return list && cells ? { kind: "list", list, cells } : null;
}

const same = (a: string | undefined, b: string) => (a ?? "").replace(/\s+/g, "") === b.replace(/\s+/g, "");

/** 지금 입력에 그 제안을 넣을 수 있는가.
 *  open 넣을 수 있다 / present 이미 있다 / taken 사람이 적은 산출근거가 있다(덮지 않는다) / none '해당 없음' / full 줄 수 상한 */
export type SuggestState = "open" | "present" | "taken" | "none" | "full";

export function suggestState(input: BudgetInput, config: BudgetConfig, s: Suggestion): SuggestState {
  const place = placeOf(config, s.category);
  if (!place) return "none";
  if (input.none.includes(place.kind === "activity" ? "activity" : place.list)) return "none";
  if (place.kind === "activity") {
    const now = input.activity[s.category]?.basis;
    if (!now?.trim()) return "open";
    return same(now, s.basis) ? "present" : "taken";
  }
  if (input[place.list].some((row) => same(row[place.cells.name], s.name))) return "present";
  return input[place.list].length >= config.max_rows ? "full" : "open";
}

/** 제안을 넣은 입력 — 넣을 수 없으면 그대로. 수량·단가·금액은 만들지 않는다(빈칸). */
export function applySuggestion(input: BudgetInput, config: BudgetConfig, s: Suggestion): BudgetInput {
  const place = placeOf(config, s.category);
  if (!place || suggestState(input, config, s) !== "open") return input;
  if (place.kind === "activity") return setActivity(input, s.category, "basis", s.basis);
  const row: Row = { [place.cells.name]: s.name, [place.cells.basis]: s.basis };
  return { ...input, [place.list]: [...input[place.list], row] };
}
