/** 메뉴 묶음 접힘 상태 — 새로 고쳐도 남게 localStorage 에 묶음 이름만 둔다(개인 데이터 아님).
 *  넓은 화면 사이드바와 좁은 화면 접는 메뉴가 같은 상태를 본다. */
import * as React from "react";

const KEY = "rra-menu-collapsed";
const listeners = new Set<() => void>();
let collapsed: readonly string[] = read();

function read(): readonly string[] {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

const snapshot = () => collapsed;

export function setGroupCollapsed(id: string, value: boolean): void {
  const next = collapsed.filter((x) => x !== id);
  if (value) next.push(id);
  collapsed = next;
  try {
    if (next.length > 0) localStorage.setItem(KEY, JSON.stringify(next));
    else localStorage.removeItem(KEY);
  } catch {
    /* 저장소 없음 — 메모리만 */
  }
  for (const l of listeners) l();
}

/** [접혔는지, 접기·펴기] */
export function useGroupCollapsed(id: string): [boolean, () => void] {
  const list = React.useSyncExternalStore(subscribe, snapshot, snapshot);
  const value = list.includes(id);
  const toggle = React.useCallback(() => setGroupCollapsed(id, !collapsed.includes(id)), [id]);
  return [value, toggle];
}

/** 시험용 — 저장소를 다시 읽는다 */
export function reloadMenuCollapse(): void {
  collapsed = read();
  for (const l of listeners) l();
}
