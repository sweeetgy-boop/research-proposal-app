/** 경로 표시 마지막 칸을 화면이 정한다 — 과제 제목처럼 화면만 아는 값.
 *  화면에서 `useCrumbTitle(project?.title)` 한 줄. 값이 비면 manifest 의 `crumb` 그대로. */
import * as React from "react";
import { useLocation } from "react-router";

interface Entry {
  pathname: string;
  title: string;
}

let current: Entry | null = null;
const listeners = new Set<() => void>();

function set(next: Entry | null) {
  current = next;
  for (const l of listeners) l();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

const snapshot = () => current;

export function useCrumbTitle(title: string | null | undefined): void {
  const { pathname } = useLocation();
  const text = (title ?? "").trim();
  React.useEffect(() => {
    if (!text) return;
    const entry = { pathname, title: text };
    set(entry);
    return () => {
      if (current === entry) set(null);
    };
  }, [pathname, text]);
}

/** 이 주소의 화면이 정한 제목 — 없으면 null (위쪽 막대가 읽는다) */
export function useCrumbTitleFor(pathname: string): string | null {
  const entry = React.useSyncExternalStore(subscribe, snapshot, snapshot);
  return entry && entry.pathname === pathname ? entry.title : null;
}
