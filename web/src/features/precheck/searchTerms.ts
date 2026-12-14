/** ② 검색어 고치기 (ADR 0082) — 칩 목록 다루기. 서버가 같은 규칙으로 다시 정리한다(길이·특수문자·검색 연산자). */
import type { SearchTermsInput, SearchTermsView } from "@/api/types-precheck";

export const TERM_MAX_CHARS = 40;
export const TERM_LIMIT = 5;

const HANGUL = /[가-힣]/;
const LATIN = /[A-Za-z]/;
// 서버 clean_keyword 와 같은 허용 글자: 글자·숫자·공백·하이픈·가운뎃점·마침표·슬래시·앰퍼샌드·플러스
const DISALLOWED = /[^\p{L}\p{N}_\s\-·./&+]/gu;
const OPERATORS = /\b(?:AND|OR|NOT)\b/g;
const EDGE = /^[\s\-·./&+]+|[\s\-·./&+]+$/g;

export type TermLang = "ko" | "en";

/** 입력값 정리 — 특수문자·검색 연산자 제거, 공백 하나로. 남는 것이 없으면 빈 문자열 */
export function cleanTerm(raw: string): string {
  return raw.normalize("NFKC").replace(DISALLOWED, " ").replace(OPERATORS, " ").replace(/\s+/g, " ").replace(EDGE, "");
}

/** 한글이 있으면 국문, 라틴 글자만 있으면 영문 */
export function termLang(text: string): TermLang | null {
  if (HANGUL.test(text)) return "ko";
  if (LATIN.test(text)) return "en";
  return null;
}

export const viewTerms = (view: SearchTermsView | null | undefined): SearchTermsInput => ({
  ko: (view?.ko ?? []).map((c) => c.text),
  en: (view?.en ?? []).map((c) => c.text),
});

export const autoTerms = (view: SearchTermsView | null | undefined): SearchTermsInput => ({
  ko: [...(view?.auto?.ko ?? [])],
  en: [...(view?.auto?.en ?? [])],
});

const norm = (s: string) => s.normalize("NFKC").toLowerCase().replace(/\s+/g, " ").trim();

export const sameTerms = (a: SearchTermsInput, b: SearchTermsInput): boolean =>
  JSON.stringify([a.ko.map(norm), a.en.map(norm)]) === JSON.stringify([b.ko.map(norm), b.en.map(norm)]);

export const termCount = (t: SearchTermsInput): number => t.ko.length + t.en.length;

export type AddResult = { terms: SearchTermsInput; error: string | null };

/** 검색어 하나 추가 — 정리·언어 판별·중복·개수 상한 */
export function addTerm(terms: SearchTermsInput, raw: string, limit = TERM_LIMIT, maxChars = TERM_MAX_CHARS): AddResult {
  const text = cleanTerm(raw);
  if (!text) return { terms, error: raw.trim() ? "검색어로 쓸 수 있는 글자가 없습니다 — 한글·영문·숫자로 적어 주세요." : "추가할 검색어를 적어 주세요." };
  if (text.length > maxChars) return { terms, error: `검색어는 ${maxChars}자까지입니다.` };
  const lang = termLang(text);
  if (!lang) return { terms, error: "검색어에는 한글이나 영문이 있어야 합니다." };
  const list = terms[lang];
  if (list.some((t) => norm(t) === norm(text))) return { terms, error: "이미 있는 검색어입니다." };
  if (list.length >= limit) return { terms, error: `${lang === "ko" ? "국문" : "영문"} 검색어는 ${limit}개까지입니다 — 하나를 지운 뒤 추가해 주세요.` };
  return { terms: { ...terms, [lang]: [...list, text] }, error: null };
}

export const removeTerm = (terms: SearchTermsInput, lang: TermLang, text: string): SearchTermsInput => ({
  ...terms,
  [lang]: terms[lang].filter((t) => t !== text),
});

/** 칩의 출처 — 서버가 준 목록(자동/직접)에 없으면 방금 넣은 것(직접) */
export function originOf(view: SearchTermsView | null | undefined, lang: TermLang, text: string): "auto" | "user" {
  const chip = (view?.[lang] ?? []).find((c) => norm(c.text) === norm(text));
  if (chip) return chip.origin === "user" ? "user" : "auto";
  return (view?.auto?.[lang] ?? []).some((t) => norm(t) === norm(text)) ? "auto" : "user";
}
