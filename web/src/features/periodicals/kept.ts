/** 저장하지 못한 채 화면이 내려간 글 — 로그인이 풀렸거나 그사이 다른 사람이 호를 확정했을 때. 같은 사람이 그 호를 다시 열면 이어 쓴다.
 *  이 창의 기억에만 둔다: 다른 계정이 로그인하면 창을 새로 열어 함께 사라진다 (ADR 0142). 남아 있으면 창을 닫을 때 붙잡는다.
 *  스스로 나가기로 한 글은 두지 않는다 — 이미 "사라집니다"라고 물었다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { isLoggedIn } from "@/auth/session";
import { issueKeys } from "./api";

const kept = new Map<string, unknown>();
const listeners = new Set<() => void>();
const warn = (e: BeforeUnloadEvent) => e.preventDefault();
const keyOf = (issue: string, name: string) => `${issue} ${name}`;

function put(key: string, value: unknown): void {
  if (value === null) kept.delete(key);
  else kept.set(key, value);
  if (kept.size) window.addEventListener("beforeunload", warn);
  else window.removeEventListener("beforeunload", warn);
  listeners.forEach((f) => f());
}
/** 두었던 것 — 꺼내지는 않는다. 화면이 붙으면 `useKeep` 이 비운다 */
export const keptOf = <T>(issue: string, name: string): T | null => (kept.get(keyOf(issue, name)) as T | undefined) ?? null;
const has = (issue: string) => [...kept.keys()].some((k) => k.startsWith(`${issue} `));
export function dropKept(issue: string): void {
  for (const k of [...kept.keys()]) if (k.startsWith(`${issue} `)) put(k, null);
}
const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => void listeners.delete(f);
};
export const useHasKept = (issue: string): boolean => React.useSyncExternalStore(subscribe, () => has(issue));

/** `value` 는 저장하지 않은 것 — 없으면 null */
export function useKeep(issue: string, name: string, value: unknown): void {
  const qc = useQueryClient();
  const now = React.useRef(value);
  React.useLayoutEffect(() => {
    now.current = value;
  });
  React.useEffect(() => {
    const key = keyOf(issue, name);
    if (kept.has(key)) put(key, null); // 이제 이 화면이 들고 있다
    return () => {
      const cached = qc.getQueryData<{ editable: boolean }>(issueKeys.one(issue, null));
      if (now.current !== null && (!isLoggedIn() || cached?.editable === false)) put(key, now.current);
    };
  }, [issue, name, qc]);
}
