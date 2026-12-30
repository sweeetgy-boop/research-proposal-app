/** ④ 에서 고치던 글을 다른 창이 저장한 새 버전 위로 옮긴다 — 순수 함수 (ADR 0143).
 *  다른 창이 건드리지 않은 칸은 문장 단위 그대로 잇고, 함께 고친 칸은 사람이 고르게 남긴다. */
import type { ReviewComment, VersionSection } from "@/api/types";
import { isDirty, previewTexts, type EditState, type SentenceState } from "./editModel";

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

/** 저장(`sent`)의 답을 기다리는 동안 더 고친 것만 새 버전 `to` 위의 고침으로 바꾼다. 쓰던 칸은 같은 자리의 같은 칸으로 남긴다 —
 *  칸이 바뀌면 한글 조합이 끊긴다. 자리를 맞출 수 없을 때만 그 섹션을 통문으로 바꾼다 */
export function editsSince(sent: EditState, now: EditState, from: VersionSection[], to: VersionSection[], revisions: Map<string, ReviewComment[]>): EditState {
  const out: EditState = {
    sentences: {},
    sectionText: {},
    note: now.note === sent.note ? "" : now.note,
    doneAnnotations: now.doneAnnotations.filter((x) => !sent.doneAnnotations.includes(x)),
  };
  const texts = previewTexts(from, now, revisions);
  for (const sec of from) {
    const [before, after] = [sent.sectionText[sec.key], now.sectionText[sec.key]];
    const bySentence = before === undefined && after === undefined;
    const moved = bySentence ? sentencesSince(sec, sent, now, to.find((x) => x.key === sec.key)) : null;
    if (moved) Object.assign(out.sentences, moved);
    else if (bySentence || after !== before) out.sectionText[sec.key] = after ?? (texts[sec.key] ?? []).join("\n");
  }
  return out;
}

const KEEP: SentenceState = { action: "keep" };
const same = (a: SentenceState, b: SentenceState) => a.action === b.action && a.text === b.text && a.commentId === b.commentId && (a.inserted ?? "") === (b.inserted ?? "");

/** 문장마다 고친 한 섹션. 저장으로 문장이 늘거나 줄면 번호가 밀린다. 지운 문장을 그 사이 되살렸으면 자리가 없어 null */
function sentencesSince(sec: VersionSection, sent: EditState, now: EditState, saved: VersionSection | undefined): Record<string, SentenceState> | null {
  const out: Record<string, SentenceState> = {};
  let next = 0;
  for (const { sentence_id: sid, text } of sec.sentences) {
    const [a, b] = [sent.sentences[sid] ?? KEEP, now.sentences[sid] ?? KEEP];
    const at = a.action === "delete" ? null : next++;
    const added = a.inserted?.trim() ? next++ : null;
    if (same(a, b)) continue;
    if (at === null) return null;
    const undone = b.action === "keep" && a.action !== "keep"; // 저장한 고침을 그 사이 되돌렸다
    const again = added !== null && a.inserted !== b.inserted; // 저장한 '뒤에 추가'를 더 고쳤다
    if (again) out[`s:${sec.key}:${added}`] = { action: "delete" };
    out[`s:${sec.key}:${at}`] = { ...b, ...(undone ? { action: "manual", text } : {}), inserted: added !== null && !again ? undefined : b.inserted };
  }
  return Object.keys(out).length === 0 || next === saved?.sentences.length ? out : null;
}
