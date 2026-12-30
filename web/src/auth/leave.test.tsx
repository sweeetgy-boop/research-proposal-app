/** 로그아웃하면 앞사람의 내용이 창에 남지 않는다 (ADR 0142) */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { act, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { mockFetch, problem } from "@/test/utils";

/** 모듈이 상태를 쥐므로(떠난 창은 되돌아오지 않는다) 시험마다 새로 읽는다 */
const heard: (() => void)[] = [];
async function fresh() {
  vi.resetModules();
  // 앞 모듈이 걸어 둔 것이 남아 있으면 같은 사건을 함께 듣는다 — 시험이 끝나면 뗀다
  for (const on of [window, document]) {
    const add = on.addEventListener.bind(on) as typeof window.addEventListener;
    vi.spyOn(on, "addEventListener").mockImplementation(((...a: Parameters<typeof add>) => {
      add(...a);
      heard.push(() => on.removeEventListener(...(a as [string, EventListener])));
    }) as never);
  }
  const leave = await import("./leave");
  const session = await import("./session");
  const api = await import("@/api/endpoints");
  const went: string[] = [];
  leave.page.replace = (to) => void went.push(to);
  return { leave, session, api, went };
}
const pagehide = () => window.dispatchEvent(new Event("pagehide"));
const revive = (persisted = true) => window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted }));
const answer = (account: string | null, kind = "staff") => ({ "/v1/session": { csrf: `c-${account}`, expires_in: 1, kind, label: "직원", account } });

beforeEach(() => {
  window.name = "";
  sessionStorage.clear();
  localStorage.clear();
});
afterEach(() => {
  vi.restoreAllMocks();
  for (const off of heard.splice(0)) off();
  document.documentElement.style.display = "";
  vi.unstubAllGlobals();
});

describe("로그아웃", () => {
  it("이름을 모르는 열쇠까지 모두 비우고 페이지를 새로 연다 — 떠나는 사이에 다시 적힌 것도", async () => {
    mockFetch({ "/v1/session": () => new Response(null, { status: 204 }) });
    const { api, went, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    sessionStorage.setItem("나중에-생길-열쇠", "앞사람의 글");
    await api.logout("/");
    expect(went).toEqual(["/"]);
    expect(sessionStorage.length).toBe(0);
    expect(document.documentElement.style.display).toBe("none");
    sessionStorage.setItem("rra-idea", "늦게 적힌 글");
    pagehide();
    expect(sessionStorage.length).toBe(0);
  });

  it("서버의 답이 브라우저 저장소를 지워도 테마와 메뉴 접힘은 돌아오고, 로그인 번호는 서버를 기다리지 않고 지운다", async () => {
    let answerNow: (r: Response) => void = () => undefined;
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((done) => (answerNow = done))));
    const { api, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    localStorage.setItem("rra-theme", "dark");
    localStorage.setItem("rra-menu-collapsed", '["info"]');
    const out = api.logout("/");
    expect(localStorage.getItem(session.SHARED_KEY)).toBe("-"); // 다른 탭은 이것을 보고 비운다
    localStorage.clear(); // Clear-Site-Data
    answerNow(new Response(null, { status: 204 }));
    await out;
    expect({ ...localStorage }).toEqual({ "rra-theme": "dark", "rra-menu-collapsed": '["info"]', "rra-seen": "1" });
  });

  it("저장을 기다리는 동안 주소를 옮기거나 창을 닫아도 로그아웃된다. 멈추고 묻게 되면 그만둔다", async () => {
    const { calls } = mockFetch({ "/v1/session": () => new Response(null, { status: 204 }) });
    const { api, session } = await fresh();
    pagehide(); // 앞 시험이 걸어 둔 것
    session.setSession("t", "staff", "직원", "aa");
    api.logoutOnExit()();
    pagehide();
    expect(calls).toHaveLength(0);
    expect(session.getCsrf()).toBe("t");
    expect(sessionStorage.getItem("rra-csrf")).toBe("t");
    api.logoutOnExit();
    pagehide();
    expect(calls).toHaveLength(1);
    expect(calls[0]).toMatchObject({ init: { method: "DELETE", keepalive: true, headers: { "x-rra-csrf": "t" } } });
    expect({ ...sessionStorage }).toEqual({ "rra-logout-pending": "t" }); // 다음 페이지가 끝났는지 확인한다
    expect(localStorage.getItem(session.SHARED_KEY)).toBe("-");
  });

  it("서버가 답하지 않으면 5초까지만 기다린다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    const { api, went, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    vi.useFakeTimers();
    try {
      void api.logout("/");
      await vi.advanceTimersByTimeAsync(4_900);
      expect(went).toEqual([]);
      await vi.advanceTimersByTimeAsync(200);
      expect(went).toEqual(["/"]);
    } finally {
      vi.useRealTimers();
    }
    expect(sessionStorage.getItem("rra-logout-pending")).toBe("t");
  });

  it("서버의 답을 기다리는 동안 떠나도 남기지 않는다", async () => {
    vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>(() => undefined)));
    const { api, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    void api.logout("/");
    pagehide();
    expect({ ...sessionStorage }).toEqual({ "rra-logout-pending": "t" });
  });

  it.each([
    ["끊김", () => Promise.reject(new TypeError("offline")), "t"],
    ["거절", (m: string) => Promise.resolve(new Response(null, { status: m === "GET" ? 200 : 403 })), "t"],
    ["서버 오류", (m: string) => Promise.resolve(new Response(null, { status: m === "GET" ? 200 : 500 })), "t"],
    ["이미 끊겨 있음", () => Promise.resolve(new Response(null, { status: 401 })), null],
    ["거절됐지만 로그인은 없음", (m: string) => Promise.resolve(new Response(null, { status: m === "GET" ? 401 : 403 })), null],
  ])("서버의 로그인을 끊지 못해도 이 창은 비우고, 다음 페이지가 이어서 끊게 남긴다 — %s", async (_n, answer, pending) => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => answer(init.method!)));
    const { api, went, session } = await fresh();
    pagehide();
    session.setSession("t", "staff", "직원", "aa");
    sessionStorage.setItem("rra-idea", "글");
    await api.logout("/");
    expect(went).toEqual(["/"]);
    expect({ ...sessionStorage }).toEqual(pending ? { "rra-logout-pending": pending } : {});
  });

  it("서버의 답이 저장소를 지운 것을 다른 탭의 로그아웃으로 읽지 않는다 — 묻지도, 까닭을 적지도 않고 이 창의 로그아웃을 마친다", async () => {
    let answerNow: (r: Response) => void = () => undefined;
    const fetch = vi.fn((url: string) => (url === "/v1/session" ? new Promise<Response>((done) => (answerNow = done)) : Promise.resolve(new Response("{}"))));
    vi.stubGlobal("fetch", fetch);
    const { api, leave, went, session } = await fresh();
    leave.watchWindow();
    session.setSession("t", "staff", "직원", "aa");
    const out = api.logout("/");
    localStorage.clear(); // Clear-Site-Data — 답보다 이 사건이 먼저 올 수 있다
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    void api.getHealth(); // 그동안 앞사람의 요청은 나가지 않는다
    await new Promise((r) => setTimeout(r, 5));
    expect([fetch.mock.calls.length, went]).toEqual([1, []]);
    answerNow(new Response(null, { status: 204 }));
    await out;
    revive(); // 뒤로 가기로 되살아나도 다른 탭의 일이라고 하지 않는다
    expect([went, window.name]).toEqual([["/", window.location.pathname], ""]);
  });

  it("이 창의 로그인이 맞는지 서버에 묻는 사이에 로그아웃해도 다른 탭의 일로 읽지 않는다", async () => {
    const answers: Record<string, (r: Response) => void> = {};
    vi.stubGlobal("fetch", vi.fn((_url: string, init?: RequestInit) => new Promise<Response>((done) => (answers[init?.method ?? "GET"] = done))));
    const { api, leave, went, session } = await fresh();
    leave.watchWindow();
    session.setSession("t", "staff", "직원", "aa");
    localStorage.removeItem(session.SHARED_KEY);
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    await waitFor(() => expect(answers.GET).toBeDefined());
    const out = api.logout("/");
    answers.GET!(new Response(null, { status: 401 })); // 로그아웃이 먼저 닿아 세션이 없다
    await new Promise((r) => setTimeout(r, 5));
    expect([went, window.name]).toEqual([[], ""]);
    answers.DELETE!(new Response(null, { status: 204 }));
    await out;
    expect([went, window.name]).toEqual([["/"], ""]);
  });

  it("로그아웃을 누르기 전에 떠나려다 만 것과 앱이 스스로 낸 사건은 떠나는 것으로 세지 않는다", async () => {
    mockFetch({ "/v1/session": () => new Response(null, { status: 204 }) });
    const { api, leave, went, session } = await fresh();
    const leaving = (real: boolean) => {
      leave.exit.real = () => real;
      window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    };
    session.setSession("t", "staff", "직원", "aa");
    leaving(true); // 로그아웃을 누르기 전에 떠나려다 만 것은 세지 않는다
    api.logoutOnExit()();
    leaving(false); // 앱이 스스로 낸 사건
    await api.logout("/");
    expect(went).toEqual(["/"]);
  });

  it("로그아웃하는 동안 사람이 다른 주소로 떠나면 그 길을 막지 않는다. 끝내 열리지 않으면 홈을 연다", async () => {
    mockFetch({ "/v1/session": () => new Response(null, { status: 204 }) });
    const { api, leave, went, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    api.logoutOnExit()();
    leave.exit.real = () => true;
    window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    vi.useFakeTimers();
    try {
      sessionStorage.setItem("rra-idea", "글");
      void api.logout("/");
      await vi.advanceTimersByTimeAsync(1);
      expect([went, sessionStorage.length, document.documentElement.style.display]).toEqual([[], 0, "none"]);
      await vi.advanceTimersByTimeAsync(10_000);
      expect(went).toEqual(["/"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("떠나는 창은 요청을 보내지 않고, 창 닫기도 붙잡지 않는다", async () => {
    const { calls } = mockFetch({ "/v1/session": () => new Response(null, { status: 204 }), "/healthz": {} });
    const { api } = await fresh();
    const hold = (e: Event) => e.preventDefault();
    window.addEventListener("beforeunload", hold);
    await api.logout();
    const before = calls.length;
    void api.getHealth();
    await Promise.resolve();
    expect(calls.length).toBe(before);
    expect(window.dispatchEvent(new Event("beforeunload", { cancelable: true }))).toBe(true);
    window.removeEventListener("beforeunload", hold);
  });
});

describe("풀린 뒤 다시 로그인", () => {
  const login = { kind: "staff", staff_no: "x" } as const;

  it("같은 계정이면 쓰던 글이 남고 페이지도 그대로다", async () => {
    mockFetch(answer("aa"));
    const { api, session, went } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    sessionStorage.setItem("rra-idea", "내 글");
    session.clearSession();
    await api.login(login);
    expect(sessionStorage.getItem("rra-idea")).toBe("내 글");
    expect(went).toEqual([]);
    expect(session.getCsrf()).toBe("c-aa");
  });

  it.each([
    ["다른 사번", "aa", "bb"],
    ["공용 계정이 다시", null, null],
    ["공용 계정 뒤의 사번", null, "aa"],
    ["사번 뒤의 공용 계정", "aa", null],
  ])("%s — 비우고 새로 열며, 새 로그인만 남는다. 화면은 이어지지 않는다", async (_n, before, after) => {
    mockFetch(answer(after));
    const { api, session, went } = await fresh();
    session.setSession("t", "staff", "직원", before);
    sessionStorage.setItem("rra-idea", "앞사람의 글");
    session.clearSession();
    let went_on = false;
    void api.login(login).then(() => (went_on = true));
    await waitFor(() => expect(went).toEqual([window.location.pathname]));
    pagehide();
    expect(sessionStorage.getItem("rra-idea")).toBeNull();
    expect(sessionStorage.getItem("rra-csrf")).toBe(`c-${after}`);
    await Promise.resolve();
    expect(went_on).toBe(false);
  });

  it("새로 고친 뒤에도 누구의 창이었는지 안다. 표식이 없던 때의 글도 남의 것으로 본다. 빈 창은 비울 것이 없다", async () => {
    let { session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    session.clearSession();
    ({ session } = await fresh());
    expect([session.windowOwner(), session.leftBySomeoneElse("aa"), session.leftBySomeoneElse("bb")]).toEqual(["account", false, true]);
    sessionStorage.clear();
    sessionStorage.setItem("rra-idea", "글");
    ({ session } = await fresh());
    expect([session.windowOwner(), session.leftBySomeoneElse("aa")]).toEqual(["always", true]);
    sessionStorage.clear();
    ({ session } = await fresh());
    expect([session.windowOwner(), session.leftBySomeoneElse("aa"), session.leftBySomeoneElse(null)]).toEqual([null, false, false]);
  });
});

describe("여러 탭", () => {
  /** 다른 탭이 한 일 — 저장소를 바꾸면 이 탭에 사건이 온다 */
  const elsewhere = (value: string | null) => {
    if (value === null) localStorage.removeItem("rra-login");
    else localStorage.setItem("rra-login", value);
    window.dispatchEvent(new StorageEvent("storage", { key: "rra-login", newValue: value }));
  };
  const mine = async (account: string | null = "aa") => {
    const all = await fresh();
    all.leave.watchWindow();
    all.session.setSession("t", "staff", "직원", account);
    sessionStorage.setItem("rra-idea", "이 탭의 글");
    return all;
  };

  it("다른 탭에서 로그아웃하면 이 탭도 비우고 홈을 새로 연다", async () => {
    const { went } = await mine();
    elsewhere("-");
    expect(went).toEqual(["/"]);
    expect(sessionStorage.length).toBe(0);
  });

  it.each([
    ["세션이 이 창의 것이면 그대로 두고 번호만 다시 적는다", { current: true }, false],
    ["다른 세션이면 비운다", { current: false }, true],
    ["끊겨 있으면 비운다", null, true],
    ["답이 없으면 비운다", "offline", true],
  ])("localStorage 만 지워졌으면 서버에 묻는다 — %s. 묻는 동안 요청은 기다린다", async (_n, body, leaves) => {
    const { calls } = mockFetch({ "/v1/session": () => (body === "offline" ? Promise.reject(new TypeError("끊김")) : (body ?? problem(401, "인증 필요"))), "/healthz": { status: "ok" } });
    const { went, api, session } = await mine();
    const before = localStorage.getItem("rra-login");
    elsewhere(null);
    let got = false;
    void api.getHealth().then(() => (got = true));
    await waitFor(() => expect(leaves ? went : got).toEqual(leaves ? ["/"] : true));
    expect(calls.map((c) => c.url)).toEqual(leaves ? ["/v1/session"] : ["/v1/session", "/healthz"]);
    expect(calls[0]!.init?.headers).toMatchObject({ "x-rra-csrf": "t" });
    if (leaves) return;
    expect(went).toEqual([]);
    expect(localStorage.getItem("rra-login")).toBe(before);
    expect([sessionStorage.getItem("rra-idea"), session.getCsrf()]).toEqual(["이 탭의 글", "t"]);
  });

  it.each([["다른 사번", "aa", "bb/1", true], ["같은 사번", "aa", "aa/1", false], ["공용 계정", null, "?/1", true]])("다른 탭에서 %s이 로그인하면", async (_n, account, now, leaves) => {
    const { went, session } = await mine(account);
    elsewhere(now);
    expect(went).toEqual(leaves ? ["/"] : []);
    expect(session.getCsrf()).toBe("t");
    expect(localStorage.getItem("rra-login")).toBe(now); // 지금 로그인한 사람의 것은 지우지 않는다
  });

  it("알림을 받지 못한 탭도 깨어날 때, 그리고 요청을 보내기 직전에 알아챈다", async () => {
    const { calls } = mockFetch({ "/healthz": {} });
    const one = await mine();
    localStorage.setItem("rra-login", "bb/1"); // 사건이 오지 않았다
    void one.api.getHealth();
    await Promise.resolve();
    expect([calls.length, one.went]).toEqual([0, ["/"]]);
    const two = await mine();
    localStorage.setItem("rra-login", "-");
    document.dispatchEvent(new Event("visibilitychange"));
    expect(two.went).toEqual(["/"]);
  });

  it("아무도 로그인하지 않은 탭은 그대로 둔다", async () => {
    const { leave, went } = await fresh();
    leave.watchWindow();
    elsewhere("bb/1");
    elsewhere(null);
    expect(went).toEqual([]);
  });

  it("로그아웃이 브라우저 저장소를 지워도 테마와 메뉴 접힘은 남고, 로그인 번호는 남지 않는다", async () => {
    mockFetch({
      "/v1/session": () => {
        localStorage.clear(); // Clear-Site-Data
        return new Response(null, { status: 204 });
      },
    });
    const { api, session } = await fresh();
    session.setSession("t", "staff", "직원", "aa");
    localStorage.setItem("rra-theme", "dark");
    await api.logout();
    expect({ ...localStorage }).toEqual({ "rra-theme": "dark", "rra-seen": "1" });
  });
});

describe("저장소가 온전하지 않은 브라우저", () => {
  const breaks = (store: Storage, how: { get?: boolean; set?: (key: string) => boolean }) => {
    const real = Object.getPrototypeOf(store) as Storage;
    const { setItem, getItem } = real;
    vi.spyOn(real, "setItem").mockImplementation(function (this: Storage, k: string, v: string) {
      if (this === store && (how.set?.(k) ?? true)) throw new DOMException("꽉 참", "QuotaExceededError");
      setItem.call(this, k, v);
    });
    if (how.get)
      vi.spyOn(real, "getItem").mockImplementation(function (this: Storage, k: string) {
        if (this === store) throw new DOMException("막힘", "SecurityError");
        return getItem.call(this, k);
      });
  };
  afterEach(() => vi.restoreAllMocks());
  it.each([
    ["localStorage 읽기만", () => breaks(localStorage, {})],
    ["localStorage 막힘", () => breaks(localStorage, { get: true })],
    ["sessionStorage 읽기만", () => breaks(sessionStorage, {})],
    ["sessionStorage 막힘", () => breaks(sessionStorage, { get: true })],
    ["둘 다 읽기만", () => (breaks(localStorage, {}), breaks(sessionStorage, {}))],
    ["일부 열쇠만", () => breaks(sessionStorage, { set: (k) => k !== "rra-csrf" })],
    ["옛 로그인 번호가 남은 채 쓸 수 없음", () => (localStorage.setItem("rra-login", "bb/1"), breaks(localStorage, {}))],
  ])("%s — 로그인하자마자 비워지지 않고, 새로 고쳐도 되풀이해 열지 않으며, 로그아웃할 수 있다", async (_n, broken) => {
    const { calls } = mockFetch({ ...answer("aa"), "/healthz": {} });
    broken();
    const one = await fresh();
    one.leave.watchWindow();
    await one.api.login({ kind: "staff", staff_no: "x" });
    await one.api.getHealth();
    document.dispatchEvent(new Event("visibilitychange"));
    expect(one.went).toEqual([]);
    expect(one.session.getCsrf()).toBe("c-aa");
    const two = await fresh();
    two.leave.watchWindow();
    revive(false);
    expect(two.went.length).toBeLessThanOrEqual(1);
    await one.api.logout();
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(true);
    expect(one.went).toEqual(["/"]);
  });

  it("비워도 되살아나는 저장소면 두 번까지만 스스로 열고, 비운 채 멈춰 새로 고침을 권한다", async () => {
    const went: string[] = [];
    document.body.innerHTML = "<p>앞사람의 글</p>";
    for (let i = 0; i < 4; i++) {
      sessionStorage.setItem("rra-csrf", "심은 값");
      localStorage.setItem("rra-login", "bb/1");
      const all = await fresh();
      expect(all.leave.leaveIfTaken()).toBe(true);
      went.push(...all.went);
    }
    expect(went).toEqual(["/", "/"]);
    expect(document.body.textContent).not.toContain("앞사람의 글");
    expect(screen.getByRole("alert")).toHaveTextContent("이 창을 비웠습니다.");
    expect(document.documentElement.style.display).toBe("");
    const last = await fresh();
    last.leave.page.replace = (to) => void went.push(to);
    screen.getByRole("button", { name: "새로 고침" }).click();
    expect(window.name).toBe("");
    document.body.replaceChildren();
  });
});

it("보관된 페이지가 되살아나면 — 로그인이 그대로일 때만 그대로 둔다", async () => {
  const { leave, session, went } = await fresh();
  leave.watchWindow();
  session.setSession("t", "staff", "직원", "aa");
  revive();
  expect(went).toEqual([]);
  sessionStorage.setItem("rra-csrf", "다른 로그인");
  revive(false); // 처음 열린 것
  expect(went).toEqual([]);
  revive();
  expect(went).toEqual([window.location.pathname]);
  expect(sessionStorage.getItem("rra-csrf")).toBe("다른 로그인"); // 지금 로그인한 사람의 것은 지우지 않는다
});

it("새로 열어도 남는 저장소는 sessionStorage 와 정해진 localStorage 뿐이다", () => {
  const src = path.resolve(import.meta.dirname, "..");
  const files = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f) && !f.startsWith("test/"));
  const using = (word: RegExp) => files.filter((f) => word.test(readFileSync(path.join(src, f), "utf8").replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, ""))).sort();
  expect(using(/\blocalStorage\b/)).toEqual(["app/menuCollapse.ts", "auth/leave.ts", "auth/session.ts", "components/ThemeToggle.tsx"]); // 메뉴 묶음 이름·테마·지금 로그인의 번호만 — 글은 두지 않는다
  expect(using(/\bindexedDB\b|\bcaches\.|document\.cookie\b|serviceWorker\b/)).toEqual([]);
  expect(using(/history\.(push|replace)State/)).toEqual(["lib/useLeaveGuard.ts"]); // 같은 주소를 한 칸 더 쌓을 뿐 — 글을 싣지 않는다
  expect(using(/window\.name\b/)).toEqual(["auth/leave.ts"]); // 스스로 새로 연 시각만
});

it("다시 읽었는데 403·404 면 전에 받은 내용을 버린다. 그 밖의 오류면 그대로 둔다", async () => {
  vi.resetModules();
  const { makeQueryClient } = await import("@/api/queryClient");
  const { request } = await import("@/api/client");
  let next: unknown = { text: "남의 본문" };
  mockFetch({ "/doc": () => next });
  const qc = makeQueryClient();
  const Doc = () => {
    const q = useQuery({ queryKey: ["doc"], queryFn: () => request<{ text: string }>("/doc") });
    return <p>{q.data ? q.data.text : q.isError ? "볼 수 없음" : "읽는 중"}</p>;
  };
  render(<QueryClientProvider client={qc}><Doc /></QueryClientProvider>);
  await screen.findByText("남의 본문");
  next = problem(409, "잠김");
  await act(() => qc.refetchQueries());
  expect(screen.getByText("남의 본문")).toBeInTheDocument();
  for (const status of [403, 404]) {
    next = problem(status, "없음");
    await act(() => qc.refetchQueries());
    await screen.findByText("볼 수 없음");
    next = { text: "남의 본문" };
    await act(() => qc.refetchQueries());
    await screen.findByText("남의 본문");
  }
});
