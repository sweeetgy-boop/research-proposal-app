/** 보관함 — **사람이 쓴 글은 사람이 버리겠다고 고르기 전에는 사라지지 않는다** (ADR 0133).
 *
 *  서버에 닿았는지 확실하지 않은 글이 화면에서 내려갈 때는 어느 길이든(최신 열기·얹기·되돌리기·다른 화면으로) `stow` 를 지나 여기 쌓인다.
 *  덮어쓰지 않는다. 빠지는 길은 셋뿐이다 — 사람이 버림(`drop`), 떠나며 보낸 글이 서버에 닿음(`drop`), 지금 여는 문서에 그 글이 그대로
 *  있음(`shown`). 이 창이 열려 있는 동안만 기억에 두고(공용 PC 라 브라우저 저장소에는 쓰지 않는다), 남아 있으면 창을 닫을 때 붙잡는다. */
import * as React from "react";
import type { CellPatch, EditDoc } from "./api";
import { sameContent } from "./model";

/** own = 그 화면에서 고친 칸. 아니면 전에 자동 저장만 해 둔 칸 — 비교에서 미리 고르지 않는다 */
export interface MineCell extends CellPatch { own: boolean }
export interface Kept { id: string; at: string; cells: readonly MineCell[] }

/** 내려놓을 수 있는 화면 한 벌 */
export interface Stowable { doc: { ref: string }; screen: string; loose(): MineCell[] }

const NONE: readonly Kept[] = [];
const lists = new Map<string, readonly Kept[]>();
const listeners = new Set<() => void>();
const going = new Map<string, Promise<unknown>>();

const warn = (e: BeforeUnloadEvent) => e.preventDefault();
function put(ref: string, next: readonly Kept[]): void {
  const left = next.filter((k) => k.cells.length);
  if (left.length) lists.set(ref, left);
  else lists.delete(ref);
  if (lists.size) window.addEventListener("beforeunload", warn);
  else window.removeEventListener("beforeunload", warn);
  for (const l of listeners) l();
}

export const keptOf = (ref: string): readonly Kept[] => lists.get(ref) ?? NONE;

/** 화면을 내려놓기 **직전에 바로**(기다리지 않고) 부른다. 같은 화면을 두 번 내려놓으면 나중 글만 남는다 — 그 화면에서 이어 쓴 글이다 */
export function stow(desk: Stowable): string | null {
  const cells = desk.loose();
  if (!cells.length) return null;
  const { ref } = desk.doc;
  put(ref, [{ id: desk.screen, at: new Date().toISOString(), cells }, ...keptOf(ref).filter((k) => k.id !== desk.screen)]);
  return desk.screen;
}
export const drop = (ref: string, id: string): void => put(ref, keptOf(ref).filter((k) => k.id !== id));

/** 이 문서를 화면에 연다 — 그 안에 그대로 있는 글은 보관할 까닭이 없다 */
export function shown(doc: EditDoc): void {
  if (!keptOf(doc.ref).length) return;
  const now = new Map(doc.cells.map((c) => [c.key, c.blocks]));
  put(doc.ref, keptOf(doc.ref).map((k) => ({ ...k, cells: k.cells.filter((c) => !sameContent(c.blocks, now.get(c.key) ?? [])) })));
}

/** 떠나면서 보낸 글이 닿기 전에 같은 문서를 다시 열면 옛 글이 보인다 — 잠깐 기다릴 수 있게 */
export function sending(ref: string, work: Promise<unknown>): void {
  const mine: Promise<unknown> = work.finally(() => going.get(ref) === mine && going.delete(ref));
  going.set(ref, mine);
}
export const pending = (ref: string): Promise<unknown> | undefined => going.get(ref);
export const sent = (ref: string, ms: number): Promise<unknown> => Promise.race([going.get(ref), new Promise((r) => setTimeout(r, going.has(ref) ? ms : 0))]);

export function useKept(ref: string): readonly Kept[] {
  return React.useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => keptOf(ref),
  );
}
