/** 특허 문서 화면의 순수 규칙 (ADR 0104) — 시험이 이 함수들을 바로 본다. 검증·점검은 서버 도메인 규칙
 *  (`domain/rules/patents`·`patent_terms`)이 한다 — 화면은 입력 모양과 안내만 만든다. */
import { openDocs } from "@/lib/lockedDoc";
import type { ProjectRef } from "@/app/feature";
import type { ClaimOut, PatentKind, RefSign, SpecDraftIn, SpecView } from "./api";

export const PATENT_KINDS: PatentKind[] = ["prior_art", "invention_disclosure", "patent_spec"];
export const STEP_LABELS: Record<PatentKind, string> = {
  prior_art: "선행기술 조사서",
  invention_disclosure: "직무발명 신고서",
  patent_spec: "명세서·청구항",
};
/** 서버 `REVIEW_BANNER` 와 같다 — 응답이 오기 전 목록 화면에도 보인다 */
export const REVIEW_BANNER = "변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오";
export const PLAN_KIND = "research_plan";

export interface SourceChoice {
  /** "run" = 앱 제안서, "plan" = 연구계획서 문서 */
  origin: "run" | "plan";
  id: string;
  label: string;
}

/** 과제 폴더의 제안서·연구계획서 — 선행기술 조사의 대상(최근 것 먼저) */
export function sourcesOf(project: ProjectRef | undefined): SourceChoice[] {
  // 잠긴 문서(ADR 0108)는 조사 대상으로 고를 수 없다
  const docs = openDocs(project?.documents).sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""));
  const out: SourceChoice[] = [];
  for (const d of docs) {
    const title = d.title?.trim() || "제목 없음";
    if (d.kind === "proposal" && (d.source ?? "run") === "run") out.push({ origin: "run", id: d.doc_id, label: `제안서 — ${title}` });
    else if (d.kind === PLAN_KIND) out.push({ origin: "plan", id: d.doc_id, label: `연구계획서 — ${title}` });
  }
  return out;
}

export const linesToText = (lines: readonly string[] | string | undefined): string =>
  typeof lines === "string" ? lines : (lines ?? []).join("\n");

/** 여러 줄 칸 → 문장 목록(빈 줄 뺌) */
export const textToLines = (text: string): string[] =>
  text
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

/** 서버와 같은 부호 꼴 — 10 · 10a · 100-1 · 10' */
const SIGN = /^\d{1,4}[a-zA-Z]?(?:-\d{1,3})?'?$/;
export const isSign = (s: string) => SIGN.test(s.trim());

export interface ClaimDraft {
  kind: "independent" | "dependent";
  refers: string;
  text: string;
}

export const claimDrafts = (claims: readonly ClaimOut[]): ClaimDraft[] =>
  claims.map((c) => ({ kind: c.kind, refers: c.refers ? String(c.refers) : "", text: c.text }));

/** 저장 전 안내 — 서버가 같은 규칙으로 막는다(이것은 단추를 잠그는 데만 쓴다) */
export function specProblem(signs: readonly RefSign[], claims: readonly ClaimDraft[]): string | null {
  const bad = signs.find((s) => (s.sign.trim() || s.name.trim()) && !isSign(s.sign));
  if (bad) return `부호는 숫자 1~4자리(끝에 영문자 하나·붙임표 번호 가능)로 적어 주십시오: ${bad.sign.trim() || "(빈칸)"}`;
  const kept = claims.filter((c) => c.text.trim());
  if (kept[0] && kept[0].kind !== "independent") return "첫 청구항은 독립항이어야 합니다.";
  for (let i = 0; i < kept.length; i++) {
    const c = kept[i]!;
    if (c.kind !== "dependent") continue;
    const n = Number(c.refers);
    if (!Number.isInteger(n) || n < 1 || n > i) return `종속항은 앞의 청구항만 인용할 수 있습니다 — 청구항 ${i + 1}번을 확인해 주십시오.`;
  }
  return null;
}

/** 편집기 상태 → 저장·점검 몸통 */
export function specDraft(sections: Record<string, string>, signs: readonly RefSign[], claims: readonly ClaimDraft[]): SpecDraftIn {
  return {
    sections: Object.fromEntries(Object.entries(sections).map(([k, v]) => [k, textToLines(v)])),
    reference_signs: signs.filter((s) => s.sign.trim() || s.name.trim()).map((s) => ({ sign: s.sign.trim(), name: s.name.trim() })),
    claims: claims
      .filter((c) => c.text.trim())
      .map((c) => ({ kind: c.kind, refers: c.kind === "dependent" && c.refers ? Number(c.refers) : null, text: c.text.trim() })),
  };
}

export const sectionTexts = (spec: SpecView): Record<string, string> =>
  Object.fromEntries(spec.sections.map((s) => [s.key, linesToText(s.lines)]));

/** 다음 문서 AI 경로 이름 */
export const nextStep = (kind: PatentKind): "disclosure" | "spec" | null =>
  kind === "prior_art" ? "disclosure" : kind === "invention_disclosure" ? "spec" : null;
