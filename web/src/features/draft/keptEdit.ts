/** ④ 에서 고치던 글 — 로그인이 풀려 화면이 내려가면 여기 두었다가, 같은 사람이 다시 로그인해 그 화면을 열면 이어 준다.
 *  이 창의 기억에만 둔다: 다른 계정이 로그인하면 창을 새로 열어 함께 사라진다 (ADR 0142). 남아 있으면 창을 닫을 때 붙잡는다. */
import type { EditState } from "./editModel";

export interface KeptEdit { state: EditState; version: number }
const kept = new Map<string, KeptEdit>();
const warn = (e: BeforeUnloadEvent) => e.preventDefault();

export function keepEdit(runId: string, edit: KeptEdit): void {
  kept.set(runId, edit);
  window.addEventListener("beforeunload", warn);
}
/** 꺼내면 비운다 */
export function takeEdit(runId: string): KeptEdit | null {
  const edit = kept.get(runId) ?? null;
  kept.delete(runId);
  if (kept.size === 0) window.removeEventListener("beforeunload", warn);
  return edit;
}
