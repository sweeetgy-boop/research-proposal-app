/** 자리로 바로 가기(`?at=`) — 다른 화면이 아는 이름(칸 key 나 문서 안 요소의 번호)으로 이 문서의 칸을 찾는다. 이름과 문단을 잇는 것은
 *  서버가 준 `places` 이고, 문서 종류는 묻지 않는다. */
import type { EditDoc } from "./api";

export interface Place { key: string; block?: string }

/** 그 이름의 칸 → 그 이름의 문단이 든 칸 → 그 이름으로 시작하는 첫 칸("s3" → "s3.0"). 없으면 null */
export function placeOf(doc: Pick<EditDoc, "cells">, at: string): Place | null {
  if (doc.cells.some((c) => c.key === at)) return { key: at };
  for (const c of doc.cells) {
    const block = c.places && Object.hasOwn(c.places, at) ? c.places[at] : undefined;
    if (block !== undefined) return { key: c.key, block };
  }
  const first = doc.cells.find((c) => c.key.startsWith(`${at}.`));
  return first ? { key: first.key } : null;
}

export const editorPath = (docRef: string, at?: string): string => `/editor/${encodeURIComponent(docRef)}${at ? `?at=${encodeURIComponent(at)}` : ""}`;
