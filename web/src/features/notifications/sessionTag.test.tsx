/** 세션 꼬리표 (ADR 0093) — 한 탭에서 사람이 바뀌면 앞사람의 알림·관리자 캐시를 **메모리에서** 지운다.
 *  (보통의 시험 도우미는 안 쓰는 캐시를 곧바로 버려 이 동작이 가려진다 — 여기서는 오래 쥐는 캐시로 본다.) */
import { act, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { clearSession, setSession } from "@/auth/session";
import { sessionEpoch, useDropOtherSessions, useSessionEpoch } from "./sessionTag";

const ADDRESS = "fixture-not-a-person-01@korail.com";

function Probe({ onEpoch }: { onEpoch: (n: number) => void }) {
  useDropOtherSessions("notifications");
  onEpoch(useSessionEpoch());
  return null;
}

afterEach(() => clearSession());

it("꼬리표는 세션이 바뀔 때만 는다", () => {
  setSession("c1", "staff", "직원");
  const first = sessionEpoch();
  expect(sessionEpoch()).toBe(first); // 같은 세션 — 그대로
  clearSession();
  const out = sessionEpoch();
  expect(out).toBe(first + 1);
  setSession("c2", "staff", "직원");
  expect(sessionEpoch()).toBe(out + 1);
});

it("세션이 바뀌면 앞사람의 캐시(알림 제목·메일 주소)가 메모리에서 사라진다", () => {
  const qc = new QueryClient({ defaultOptions: { queries: { gcTime: 60 * 60_000, retry: false } } }); // 한 시간 쥔다
  setSession("c1", "staff", "직원");
  let epoch = 0;
  render(
    <QueryClientProvider client={qc}>
      <Probe onEpoch={(n) => (epoch = n)} />
    </QueryClientProvider>,
  );
  const mine = epoch;
  qc.setQueryData(["notifications", "prefs", mine], { email: ADDRESS });
  qc.setQueryData(["notifications", "list", mine], { items: [{ title: "앞사람의 알림" }] });
  qc.setQueryData(["admin", "overview", mine], { ok: true }); // 다른 뿌리 — 이 훅이 지우는 것이 아니다
  qc.setQueryData(["runs"], ["다른 기능의 캐시"]);
  const held = () => JSON.stringify(qc.getQueryCache().getAll().map((q) => [q.queryKey, q.state.data]));
  expect(held()).toContain(ADDRESS);

  act(() => clearSession()); // 로그아웃
  expect(epoch).toBe(mine + 1);
  expect(held()).not.toContain(ADDRESS);
  expect(held()).not.toContain("앞사람의 알림");
  expect(qc.getQueryData(["notifications", "prefs", mine])).toBeUndefined();
  expect(qc.getQueryData(["runs"])).toEqual(["다른 기능의 캐시"]); // 남의 캐시는 건드리지 않는다
  expect(qc.getQueryData(["admin", "overview", mine])).toEqual({ ok: true });

  act(() => setSession("c2", "staff", "직원")); // 다음 사람
  qc.setQueryData(["notifications", "prefs", epoch], { email: null });
  expect(qc.getQueryData(["notifications", "prefs", epoch])).toEqual({ email: null }); // 지금 세션의 것은 남는다
});
