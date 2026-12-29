/** 저장하지 못한 채 화면을 떠난 글 — 이 창이 열려 있는 동안만 기억에 둔다(브라우저 저장소에는 쓰지 않는다: 공용 PC 에 글이
 *  남지 않게). 같은 문서를 다시 열면 비교 화면으로 보인다. */
import type { CellPatch } from "./api";

const kept = new Map<string, CellPatch[]>();

export const keepMine = (ref: string, cells: CellPatch[]): void => void (cells.length ? kept.set(ref, cells) : kept.delete(ref));
export const keptOf = (ref: string): CellPatch[] | null => kept.get(ref) ?? null;
export const forget = (ref: string): void => void kept.delete(ref);
