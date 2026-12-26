/** 연구동향보고서 화면 규칙 (ADR 0100) — 순수 함수. 서버 규칙은 `src/rra/domain/rules/trend_report.py`.
 *  출처 없는 문장은 쓰지 않는다 — 고친 문장에도 출처 번호가 있어야 저장 단추가 눌린다(서버도 422 로 막는다). */
import type { SectionKey, TrendReport, TrendSection, TrendSentence } from "./api";

export const TOPIC_MAX = 80;
export const KEYWORDS_MAX = 5;
export const KEYWORD_MAX = 40;
export const SENTENCE_MAX = 600;

/** "배수, drainage ,, 감지" → ["배수", "drainage", "감지"] (빈 칸·같은 낱말 뺌) */
export function parseKeywords(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(/[,，\n]/)) {
    const word = raw.trim().replace(/\s+/g, " ");
    if (word && !out.includes(word)) out.push(word);
  }
  return out;
}

/** 새 보고서 입력의 문제 — 없으면 null (화면에 보일 말) */
export function inputProblem(topic: string, keywords: string[]): string | null {
  const t = topic.trim();
  if (!t) return "주제를 한 줄로 적어 주십시오.";
  if (t.length > TOPIC_MAX) return `주제는 ${TOPIC_MAX}자까지입니다.`;
  if (keywords.length > KEYWORDS_MAX) return `키워드는 ${KEYWORDS_MAX}개까지입니다.`;
  if (keywords.some((k) => k.length > KEYWORD_MAX)) return `키워드 하나는 ${KEYWORD_MAX}자까지입니다.`;
  return null;
}

/** 문장 끝 출처 표시 "[1][3]" */
export function citeMarks(sources: readonly number[]): string {
  return sources.map((n) => `[${n}]`).join("");
}

/** "1, 3 [4]" → [1, 3, 4] (정수만, 같은 번호 한 번, 오름차순) */
export function parseSourceNumbers(text: string): number[] {
  const out = new Set<number>();
  for (const m of text.matchAll(/\d+/g)) {
    const n = Number(m[0]);
    if (Number.isSafeInteger(n) && n > 0) out.add(n);
  }
  return [...out].sort((a, b) => a - b);
}

export function sourceNumbersText(sources: readonly number[]): string {
  return sources.join(", ");
}

export function sectionOf(report: TrendReport, key: SectionKey): TrendSection | undefined {
  return report.sections.find((s) => s.key === key);
}

/** 편집 중인 문장 — 출처는 글로 받아 저장할 때 번호로 바꾼다 */
export interface DraftSentence {
  text: string;
  sourcesText: string;
}

export function toDraft(sentences: readonly TrendSentence[]): DraftSentence[] {
  return sentences.map((s) => ({ text: s.text, sourcesText: sourceNumbersText(s.sources) }));
}

/** 편집한 문장의 문제 — 없으면 null. 빈 글의 문장은 지운 것으로 본다(서버와 같다) */
export function editProblem(drafts: readonly DraftSentence[], known: readonly number[]): string | null {
  for (const d of drafts) {
    if (!d.text.trim()) continue;
    if (d.text.trim().length > SENTENCE_MAX) return `문장 하나는 ${SENTENCE_MAX}자까지입니다.`;
    const ns = parseSourceNumbers(d.sourcesText);
    if (ns.length === 0) return "출처 번호가 없는 문장은 저장할 수 없습니다 — 문장마다 출처 번호를 적어 주십시오.";
    const missing = ns.filter((n) => !known.includes(n));
    if (missing.length) return `출처 목록에 없는 번호가 있습니다: ${missing.join(", ")}`;
  }
  return null;
}

export function fromDraft(drafts: readonly DraftSentence[]): TrendSentence[] {
  return drafts
    .filter((d) => d.text.trim())
    .map((d) => ({ text: d.text.trim(), sources: parseSourceNumbers(d.sourcesText) }));
}

/** 자료원별 건수 한 줄 — "ScienceON 3건 · OpenAlex 논문 1건" (없으면 "찾은 자료 없음") */
export function foundLine(report: TrendReport): string {
  const rows = (report.search?.found ?? []).filter((r) => r.count > 0);
  return rows.length ? rows.map((r) => `${r.label} ${r.count}건`).join(" · ") : "찾은 자료 없음";
}

export function sourceMeta(s: { by: string; year: number | null; source_label: string }): string {
  return [s.by, s.year ? String(s.year) : "", s.source_label].filter(Boolean).join(" · ");
}

/** 찾은 자료의 목록(서술 없음)을 그려도 되는가 — AI 를 불렀고 실패했으며 그 구획이 AI 실패일 때만.
 *  서버 규칙 `materials_shown` 과 같다(서버도 그때만 보낸다 — 화면은 한 번 더 확인한다). */
export function showMaterials(report: Pick<TrendReport, "ai">, section: Pick<TrendSection, "status">): boolean {
  // 공유받은 사람의 응답에는 AI 상태가 없다 — 서버가 보일 때만 목록을 보낸다
  const failed = !report.ai || (report.ai.called && !report.ai.ok);
  return failed && section.status === "ai_failed";
}
