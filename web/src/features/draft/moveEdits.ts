/** ④ 에서 고치던 글을 다른 창이 저장한 새 버전 위로 옮긴다 — 순수 함수 (ADR 0143).
 *  다른 창이 건드리지 않은 칸은 문장 단위 그대로 잇고, 함께 고친 칸은 사람이 고르게 남긴다. */
import type { ReviewComment, VersionSection } from "@/api/types";
import { isDirty, previewTexts, type EditState } from "./editModel";

/** 두 창이 함께 고친 칸 — 지금 저장된 글과 이 창에서 고친 글 */
export interface LeftEdit { key: string; theirs: string; mine: string }
/** 고치는 중인 것 전부. `base` = 고치기 시작한 버전(고친 것이 없으면 null) */
export interface Mine { state: EditState; base: number | null; left: LeftEdit[] }

const textOf = (sections: VersionSection[], key: string) => (sections.find((s) => s.key === key)?.sentences ?? []).map((s) => s.text).join("\n");

/** 글이 같은 버전인가 — 그림·표시만 바뀐 새 버전이면 묻지 않고 옮긴다 */
export const sameTexts = (a: VersionSection[], b: VersionSection[]) =>
  a.length === b.length && a.every((s) => b.some((x) => x.key === s.key) && textOf(a, s.key) === textOf(b, s.key));

/** 고친 것도 고를 것도 없으면 기준 버전을 놓는다 */
export const settle = (m: Mine): Mine => (isDirty(m.state) || m.left.length ? m : { ...m, base: null });

export function moveEdits(state: EditState, from: VersionSection[], to: VersionSection[], revisions: Map<string, ReviewComment[]>): Omit<Mine, "base"> {
  const mine = previewTexts(from, state, revisions);
  const changed = new Set(from.map((s) => s.key).filter((key) => textOf(from, key) !== textOf(to, key)));
  const left = [...changed]
    .map((key) => ({ key, theirs: textOf(to, key), mine: (mine[key] ?? []).join("\n") }))
    .filter((x) => x.mine !== textOf(from, x.key) && x.mine !== x.theirs);
  const keep = <T,>(all: Record<string, T>, keyOf: (k: string) => string) => Object.fromEntries(Object.entries(all).filter(([k]) => !changed.has(keyOf(k))));
  return {
    state: { ...state, sentences: keep(state.sentences, (sid) => sid.split(":")[1] ?? ""), sectionText: keep(state.sectionText, (key) => key) },
    left,
  };
}
