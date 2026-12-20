/** 문서 다듬기(ADR 0099) — 화면 쪽 순수 규칙. 규칙의 본체(점검·초안 검증·최종 글)는 서버 `domain/rules/refine.py` 다. */
import type { RefineItem } from "./api";

export const REFINED_KIND = "refined_proposal";
export const MAX_EDIT_CHARS = 20_000;

/** 항목 값 → 글 칸에 넣을 글 (여러 문장은 줄마다) */
export function toText(value: unknown): string {
  if (Array.isArray(value))
    return value.filter((v) => typeof v === "string").join("\n");
  return typeof value === "string" ? value : "";
}

/** 고친 글 → 서버에 보낼 값. 여러 문장 칸은 줄마다 한 문장(빈 줄은 뺀다) */
export function toValue(
  kind: RefineItem["kind"],
  text: string,
): string | string[] {
  if (kind === "paragraphs")
    return text
      .split("\n")
      .map((t) => t.trim())
      .filter(Boolean);
  return text.trim();
}

/** 화면에 보이는 값 — 선택 칸은 선택지 이름, 비면 빈 목록 */
export function shownLines(value: unknown): string[] {
  if (Array.isArray(value))
    return value.filter(
      (v): v is string => typeof v === "string" && v.trim() !== "",
    );
  return typeof value === "string" && value.trim() ? [value] : [];
}

export const DECISION_LABELS: Record<string, string> = {
  accept: "받아들임",
  keep: "원문 유지",
  edit: "직접 고침",
};

export const PROBLEM_TONE: Record<string, string> = {
  missing: "border-destructive/40 bg-destructive/5",
  grounds: "border-amber-500/40 bg-amber-500/5",
  format: "border-sky-500/40 bg-sky-500/5",
};

/** 문제가 있는 항목을 먼저, 그 안에서는 서식 순서 — 문제 없는 항목은 접어서 보인다 */
export function splitItems(items: RefineItem[]): {
  flagged: RefineItem[];
  clean: RefineItem[];
} {
  return {
    flagged: items.filter((it) => it.problems.length > 0),
    clean: items.filter((it) => it.problems.length === 0),
  };
}

/** 한 항목의 결정을 바꿨을 때 보낼 몸통 */
export function decisionBody(
  item: RefineItem,
  choice: "accept" | "keep" | "edit" | null,
  text?: string,
  picked?: string[],
): Record<string, unknown> {
  if (choice === null) return { [item.key]: null };
  if (choice !== "edit") return { [item.key]: { choice } };
  const value =
    item.kind === "choice" ? (picked ?? []) : toValue(item.kind, text ?? "");
  return { [item.key]: { choice: "edit", value } };
}
