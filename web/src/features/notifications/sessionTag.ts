/** 로그인마다 달라지는 꼬리표 — 알림·관리자 조회의 캐시 키에 붙인다 (ADR 0093).
 *  한 탭에서 로그아웃하고 다른 사람이 로그인했을 때 앞사람의 알림 제목·메일 주소가 잠깐이라도 보이지 않게,
 *  세션이 바뀌면 키가 바뀌고 앞사람의 캐시는 지운다. 꼬리표는 숫자다(세션 값 자체를 키에 넣지 않는다). */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { getCsrf, subscribeSession } from "@/auth/session";

let seen: string | null | undefined;
let epoch = 0;

/** 세션이 바뀔 때마다 1 씩 는다 */
export function sessionEpoch(): number {
  const now = getCsrf();
  if (now !== seen) {
    seen = now;
    epoch += 1;
  }
  return epoch;
}

export function useSessionEpoch(): number {
  return React.useSyncExternalStore(subscribeSession, sessionEpoch, sessionEpoch);
}

/** 이 꼬리표가 아닌(= 다른 세션의) 캐시를 지운다 — 늘 떠 있는 것(위쪽 막대의 종·관리자 단추)이 부른다 */
export function useDropOtherSessions(root: string): void {
  const qc = useQueryClient();
  const now = useSessionEpoch();
  React.useEffect(() => {
    qc.removeQueries({ queryKey: [root], predicate: (q) => q.queryKey[q.queryKey.length - 1] !== now });
  }, [qc, root, now]);
}
