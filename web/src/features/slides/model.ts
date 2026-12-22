/** 보고회 발표자료 화면의 순수 규칙 (ADR 0105) — 시험이 이 함수들을 바로 본다.
 *  글머리의 근거 검사(지어낸 수치 거절)는 서버 도메인 규칙(`domain/rules/slides`)이 한다 — 화면은 입력 모양만 만든다. */
import { openDocs } from "@/lib/lockedDoc";
import type { ProjectRef } from "@/app/feature";
import type { SlideOut, SlidesView } from "./api";

export const SLIDES_KIND = "slides";
/** 발표자료의 근거가 되는 문서 종류 — 과제 폴더에 하나라도 있어야 [보고회 발표자료 만들기]가 보인다 */
export const SOURCE_KINDS = ["proposal", "research_plan", "report"];

export type MeetingKind = "kickoff" | "interim" | "final";

export const MEETINGS: { kind: MeetingKind; label: string; order: string; items: string[] }[] = [
  {
    kind: "kickoff",
    label: "착수보고회",
    order: "세칙 제27조 제1항의 항목 순서",
    items: ["연구기간 및 연구범위", "연구과제 수행 방법", "연구성과에 대한 실용화 방안", "관계부서의 협조가 필요한 사항"],
  },
  {
    kind: "interim",
    label: "중간보고회",
    order: "규정에 정한 순서 없음 — 앱의 구성",
    items: ["연구 목적", "추진 경과", "중간 결과", "향후 계획"],
  },
  {
    kind: "final",
    label: "최종보고회",
    order: "규정에 정한 순서 없음 — 앱의 구성",
    items: ["연구 목적", "추진 경과", "연구 결과", "향후 계획(활용)"],
  },
];

export function hasSourceDoc(project: ProjectRef): boolean {
  // 잠긴 문서(ADR 0108)는 발표자료의 근거가 되지 않는다(서버가 자료에서 뺀다)
  return openDocs(project.documents).some((d) => SOURCE_KINDS.includes(d.kind));
}

export function startPath(project: ProjectRef): string {
  return `/slides/new?project=${encodeURIComponent(project.id)}`;
}

/** 화면이 고치는 글머리 — {슬라이드 key: 글 목록} */
export type Drafts = Record<string, string[]>;

export function draftsOf(view: SlidesView): Drafts {
  return Object.fromEntries(view.slides.map((s) => [s.key, s.bullets.map((b) => b.text)]));
}

function tidy(lines: string[]): string[] {
  return lines.map((t) => t.replace(/\s+/g, " ").trim()).filter((t) => t !== "");
}

/** 저장할 고침 — 바뀐 슬라이드만, 빈 줄은 뺀다 */
export function changedSlides(view: SlidesView, drafts: Drafts): { key: string; bullets: string[] }[] {
  const out: { key: string; bullets: string[] }[] = [];
  for (const s of view.slides) {
    const now = tidy(drafts[s.key] ?? []);
    const before = s.bullets.map((b) => b.text);
    if (now.length !== before.length || now.some((t, i) => t !== before[i])) out.push({ key: s.key, bullets: now });
  }
  return out;
}

export function isDirty(view: SlidesView | undefined, drafts: Drafts): boolean {
  return view ? changedSlides(view, drafts).length > 0 : false;
}

/** 글머리가 없을 때 보이는 자리 표시 — 결과가 없는 슬라이드는 "직접 채워 주십시오" */
export function placeholderShown(slide: SlideOut, lines: string[]): string {
  return tidy(lines).length === 0 ? slide.placeholder : "";
}

export function basisLine(slide: SlideOut): string {
  if (!slide.basis.length) return slide.table ? "근거: 표만 — 문서 값 그대로" : "근거 문서 없음";
  return "근거: " + slide.basis.map((b) => `${b.source_label} · ${b.title}`).join(", ");
}
