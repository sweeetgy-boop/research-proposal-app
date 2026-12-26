/** 제안서 검토 화면의 순수 규칙 (ADR 0094) — 시험이 이 함수들을 바로 본다. */
import type { ProjectRef } from "@/app/feature";
import type {
  CriterionRow,
  FormSectionOut,
  FormValues,
  OverlapRow,
  RequiredCheck,
  Verdict,
} from "./api";

export const REVIEW_KIND = "feasibility_review";
export const SELF_CHECK_KIND = "self_check";
export const REVIEW_FORM = "standard_annex02";
export const PROPOSAL_FORM = "bylaw_annex02";

/** 별지 제2호서식 범례를 짧게 — 서버 `domain/models/feasibility.GRADE_LABELS` 와 같다 */
export const GRADE_LEGEND: { grade: "A" | "B" | "C"; text: string }[] = [
  { grade: "A", text: "반드시 연구과제로 수행할 필요가 있는 제안" },
  { grade: "B", text: "수행 여부를 세부적으로 검토할 필요가 있는 제안" },
  { grade: "C", text: "A·B등급 이외의 제안으로 연구과제로 부적합한 제안" },
];

export const CRITERIA_BASIS = "세칙 제14조①";
export const REQUIRED_BASIS = "세칙 제13조②";

/** 판단 칩의 색 — 충족 민트 · 일부 살구 · 미흡/판단 보류 회색 */
export function verdictTone(v: Verdict): "done" | "reviewing" | "writing" {
  if (v === "met" || v === "no_overlap") return "done";
  if (v === "partly" || v === "needs_check" || v === "partial_overlap") return "reviewing";
  return "writing";
}

export function requiredTone(
  status: RequiredCheck["status"],
): "done" | "reviewing" | "writing" {
  if (status === "filled") return "done";
  if (status === "partial") return "reviewing";
  return "writing";
}

/** 필수 기재사항 가운데 빠졌거나 일부만 적힌 것 */
export const missingRequired = (checks: RequiredCheck[]) =>
  checks.filter((c) => c.status !== "filled");

/** 근거가 된 중복성 행 → 그 과제의 제목(화면은 내부 번호를 보이지 않는다). 표에 없는 행은 뺀다 */
export function rowTitles(rows: string[] = [], overlap: OverlapRow[] = []): string[] {
  const byId = new Map(overlap.map((r) => [r.doc_id, r.title]));
  return rows.map((id) => byId.get(id)).filter((t): t is string => Boolean(t));
}

/** 근거 한 줄 — "근거: 연구목적 · 「과제 제목」" */
export function basisText(
  row: Pick<CriterionRow, "basis_titles" | "rows">,
  overlap?: OverlapRow[],
): string {
  const parts = [
    ...row.basis_titles,
    ...rowTitles(row.rows, overlap).map((t) => `「${t}」`),
  ];
  return parts.length ? `근거: ${parts.join(" · ")}` : "";
}

/** 과제 폴더의 제안서(앱에서 만든 것) — 자가 점검·검토서의 대상 */
export function proposalRunId(project: ProjectRef): string | null {
  const doc = (project.documents ?? []).find(
    (d) => d.kind === "proposal" && (d.source ?? "run") === "run",
  );
  return doc ? doc.doc_id : null;
}

export const hasProposal = (project: ProjectRef) =>
  proposalRunId(project) !== null;

export function selfCheckPath(project: ProjectRef): string {
  const run = proposalRunId(project);
  const q = new URLSearchParams({
    project: project.id,
    ...(run ? { run } : {}),
  });
  return `/feasibility/self-check?${q.toString()}`;
}

/** 여러 문장 칸 ↔ 입력 칸의 글(한 줄에 한 문장) */
export function toText(value: string | string[] | undefined): string {
  if (Array.isArray(value)) return value.join("\n");
  return value ?? "";
}

export function toValue(
  kind: FormSectionOut["kind"],
  text: string,
): string | string[] {
  if (kind === "paragraphs") {
    return text
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return text.trim();
}

/** 화면에서 고칠 수 있는 서식 칸 — 확정·서명 칸(blank)은 늘 비워 둔다 */
export const editableSections = (sections: FormSectionOut[]) =>
  sections.filter((s) => s.kind === "text" || s.kind === "paragraphs");

/** 고친 칸만 바꾼 값 */
export function mergeValues(
  values: FormValues,
  sections: FormSectionOut[],
  edits: Record<string, string>,
): FormValues {
  const next: FormValues = { ...values };
  for (const s of editableSections(sections)) {
    if (s.key in edits) next[s.key] = toValue(s.kind, edits[s.key] ?? "");
  }
  return next;
}

/** 두 값이 같은가 (문장 목록은 순서까지) */
export function sameValue(
  a: string | string[] | undefined,
  b: string | string[] | undefined,
): boolean {
  return toText(a) === toText(b);
}

/** 글자 수 안내 — 한 칸 2만 자를 넘으면 한글 파일에서 잘린다(서식 등록 규칙) */
export const MAX_CELL_CHARS = 20_000;
