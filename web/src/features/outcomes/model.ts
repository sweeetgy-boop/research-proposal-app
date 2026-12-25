/** 예상 성과 추천 화면의 순수 규칙 (ADR 0097) — 시험이 이 함수들을 바로 본다. */
import { openDocs } from "@/lib/lockedDoc";
import type { ProjectRef } from "@/app/feature";
import type { OutcomeBranch, OutcomesRow, OutcomesView } from "./api";

export const OUTCOMES_KIND = "expected_outcomes";
export const PLAN_KIND = "research_plan";
export const SHOWN_NAME = "예상 성과(안)";

/** 고른 후보 id — 화면에서 바꾼 것(local)이 있으면 그것, 없으면 저장된 것 */
export function chosenOf(view: OutcomesView, local: string[] | null): string[] {
  return local ?? view.chosen;
}

/** 고르기를 바꿨는가(저장할 것이 있는가) — 순서와 무관 */
export function choiceChanged(view: OutcomesView, local: string[] | null): boolean {
  if (local === null) return false;
  const a = [...local].sort();
  const b = [...view.chosen].sort();
  return a.length !== b.length || a.some((x, i) => x !== b[i]);
}

export function toggle(list: string[], id: string): string[] {
  return list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
}

/** 과제 폴더의 앱 제안서(받기의 출처) */
export function proposalRunId(project: ProjectRef): string | null {
  const doc = (project.documents ?? []).find((d) => d.kind === "proposal" && (d.source ?? "run") === "run");
  return doc ? doc.doc_id : null;
}

/** 과제 폴더의 가장 최근 연구계획서 */
export function latestPlanId(project: ProjectRef): string | null {
  const plans = openDocs(project.documents) // 잠긴 연구계획서(ADR 0108)에는 넣을 수 없다
    .filter((d) => d.kind === PLAN_KIND)
    .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""));
  return plans[0]?.doc_id ?? null;
}

/** 목록에서 가장 최근 것 — 없으면 null */
export function latest(rows: OutcomesRow[] | undefined): OutcomesRow | null {
  if (!rows || rows.length === 0) return null;
  return [...rows].sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""))[0] ?? null;
}

/** ② 패널이 받은 문서를 기억하는 키 — 같은 입력이면 같은 문서를 다시 보인다(sessionStorage) */
export function ideaSignature(idea: Record<string, unknown>): string {
  const keys = ["title_hint", "current_state", "root_cause", "limitation", "goal", "method", "scope", "differentiation"];
  const text = keys.map((k) => String(idea[k] ?? "").trim()).join("\u0001");
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0;
  return `rra.outcomes.idea.${(h >>> 0).toString(36)}`;
}

/** 접힌 줄의 한마디 — 추천이 있으면 건수, 없으면 "추천 없음", 답을 못 받았으면 "확인하지 못함" */
export function branchState(b: OutcomeBranch): string {
  if (b.candidates.length > 0) return `${b.candidates.length}건`;
  return b.failed ? "확인하지 못함" : "추천 없음";
}

/** 고른 것 가운데 연구계획서에 아직 넣지 못하는 종류 — "매뉴얼·지침 1건, 기타 2건" (없으면 빈 글) */
export function savedOnly(view: OutcomesView, chosen: string[]): string {
  return view.branches
    .filter((b) => !b.applies)
    .map((b) => ({ label: b.label, n: b.candidates.filter((c) => chosen.includes(c.id)).length }))
    .filter((x) => x.n > 0)
    .map((x) => `${x.label} ${x.n}건`)
    .join(", ");
}

/** 연구계획서에 넣을 수 있는 것을 하나라도 골랐는가 */
export function canApply(view: OutcomesView, chosen: string[]): boolean {
  return view.branches.some((b) => b.applies && b.candidates.some((c) => chosen.includes(c.id)));
}

/** 특허·논문 — 기존 건을 찾아 견주는 갈래. 부서 칸은 있을 때만 보인다(다른 종류는 없으면 빈칸) */
export function isSearched(key: string): boolean {
  return key === "patent" || key === "paper";
}
