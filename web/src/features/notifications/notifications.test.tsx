/** 알림 종·알림 설정 (ADR 0093) — 자료는 모두 지어낸 것이다(주소는 실제일 수 없는 꼴). */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, componentsOn } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, isLoggedIn, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { NotificationItem, NotifyPrefs } from "./api";
import { feature } from "./feature";
import { badgeText, bellLabel, isWorkMail, safeLink, whenText } from "./model";
import { useLeaveGuard } from "@/lib/useLeaveGuard";
import { NotificationBell } from "./NotificationBell";

const ADDRESS = "fixture-not-a-person-01@korail.com";
const REG = buildRegistry([feature]);

const item = (over: Partial<NotificationItem>): NotificationItem => ({
  id: "n-0123456789abcdef",
  kind: "deadline",
  kind_label: "기한",
  title: "지어낸 과제 — 착수보고회 7일 전",
  link: "/projects/p-aaaaaaaaaaaa",
  created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
  read: false,
  ...over,
});
const FIRST = item({});
const SECOND = item({ id: "n-fedcba9876543210", kind: "share", kind_label: "공유", title: "지어낸 문서를 공유받았습니다", link: "/docs/d-aaaaaaaaaaaa", read: true });
const PREFS: NotifyPrefs = { email: null, mail_off: false, can_mail: true, mail_ready: true };

function App() {
  return (
    <RegistryProvider registry={REG}>
      <header>
        {componentsOn(REG.topBarItems).map(({ key, Component }) => (
          <Component key={key} />
        ))}
      </header>
      <main>
        <Routes>
          {featureRoutes(REG.routes)}
          <Route path="*" element={<p>다른 화면</p>} />
        </Routes>
      </main>
    </RegistryProvider>
  );
}

type Routes_ = Parameters<typeof mockFetch>[0];
function open(route: string, routes: Routes_ = {}) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features: { notifications: true } },
    "/v1/notifications": { items: [FIRST, SECOND], unread: 1, total: 2 },
    "/v1/notifications/prefs": PREFS,
    ...routes,
  });
  return { ...fetched, ...renderWithProviders(<App />, { route }) };
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("순수 규칙", () => {
  it("사내 업무메일만", () => {
    expect([ADDRESS, ` ${ADDRESS.toUpperCase()} `, "a@korail.com"].every(isWorkMail)).toBe(true);
    for (const bad of [
      "",
      "fixture@example.com",
      "fixture@x.korail.com",
      "fixture@korail.com.evil.kr",
      `${ADDRESS}\n`,
      `${ADDRESS}, second-fixture@korail.com`,
      `시험 <${ADDRESS}>`,
      "fix ture@korail.com",
      "fixture..two@korail.com",
    ]) {
      expect(isWorkMail(bad), bad).toBe(false);
    }
  });

  it("종의 숫자·이름, 경로, 시각", () => {
    expect([0, -1, 3, 99, 100, Number.NaN].map(badgeText)).toEqual(["", "", "3", "99", "99+", ""]);
    expect(bellLabel(0)).toBe("알림");
    expect(bellLabel(3)).toBe("알림, 안 읽은 알림 3건");
    expect(["/projects", "/admin?tab=notify"].map(safeLink)).toEqual(["/projects", "/admin?tab=notify"]);
    expect(["//evil.example.com", "https://evil.example.com", "/\\evil", "", null, undefined].map(safeLink)).toEqual(Array(6).fill("/"));
    const now = new Date("2026-12-19T09:00:00Z");
    const ago = (minutes: number) => new Date(now.getTime() - minutes * 60_000).toISOString();
    expect([0, 5, 180, 30 * 60].map((m) => whenText(ago(m), now))).toEqual(["방금", "5분 전", "3시간 전", "어제"]);
    expect(whenText(ago(72 * 60), now)).toMatch(/^2026\. 12\. 1[56]\.$/);
    expect(whenText("언제", now)).toBe("");
  });
});

describe("알림 종", () => {
  it("로그인 전에는 그리지 않고 API 도 부르지 않는다", () => {
    clearSession();
    const { calls } = open("/");
    expect(screen.queryByRole("button", { name: /알림/ })).toBeNull();
    expect(calls.filter((c) => c.url.startsWith("/v1/"))).toEqual([]);
  });

  it("안 읽은 수를 보이고, 누르면 목록 — 항목을 누르면 읽음으로 하고 그 화면으로 간다", async () => {
    const { calls, container } = open("/", { [`/v1/notifications/${FIRST.id}/read`]: { ok: true, unread: 0 } });
    const bell = await screen.findByRole("button", { name: "알림, 안 읽은 알림 1건" });
    expect(screen.getByTestId("notification-badge")).toHaveTextContent("1");
    expect(bell).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(bell);
    const panel = screen.getByRole("dialog", { name: "알림" });
    const rows = within(panel).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("안 읽음 · 지어낸 과제 — 착수보고회 7일 전");
    expect(rows[0]).toHaveTextContent("기한 · 5분 전");
    expect(rows[1]).not.toHaveTextContent("안 읽음");
    await expectNoA11yViolations(container);

    await userEvent.click(within(rows[0]!).getByRole("button"));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "알림" })).toBeNull());
    const post = calls.find((c) => c.url === `/v1/notifications/${FIRST.id}/read`);
    expect(post?.init?.method).toBe("POST");
    await waitFor(() => expect(screen.getByRole("button", { name: "알림" })).toBeInTheDocument()); // 안 읽은 수 0
    expect(screen.queryByTestId("notification-badge")).toBeNull();
  });

  it("모두 읽음·알림 설정으로 가기·Esc 로 닫기", async () => {
    const { calls } = open("/", { "/v1/notifications/read-all": { marked: 1, unread: 0 } });
    await userEvent.click(await screen.findByRole("button", { name: /안 읽은 알림 1건/ }));
    await userEvent.click(screen.getByRole("button", { name: "모두 읽음" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "모두 읽음" })).toBeDisabled());
    expect(calls.some((c) => c.url === "/v1/notifications/read-all" && c.init?.method === "POST")).toBe(true);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "알림" })).toBeNull();
    expect(screen.getByRole("button", { name: "알림" })).toHaveFocus();

    await userEvent.click(screen.getByRole("button", { name: "알림" }));
    await userEvent.click(screen.getByRole("link", { name: "알림 설정" }));
    expect(await screen.findByRole("heading", { name: "알림 설정" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "알림" })).toBeNull();
  });

  it("알림이 없을 때·불러오지 못했을 때 — 내부 코드 없이 한 줄", async () => {
    const empty = open("/", { "/v1/notifications": { items: [], unread: 0, total: 0 } });
    await userEvent.click(await screen.findByRole("button", { name: "알림" }));
    expect(await screen.findByText("새 알림이 없습니다.")).toBeInTheDocument();
    empty.unmount();
    vi.unstubAllGlobals();
    open("/", { "/v1/notifications": () => problem(500, "내부 오류") });
    await userEvent.click(await screen.findByRole("button", { name: "알림" }));
    expect(await screen.findByText("알림을 불러오지 못했습니다.")).toBeInTheDocument();
  });

  it("뒤에서 읽다가 세션이 끝난 것을 알아도(401) 화면을 로그인 창으로 바꾸지 않는다", async () => {
    open("/", { "/v1/notifications": () => problem(401, "로그인이 필요합니다.") });
    const bell = await screen.findByRole("button", { name: "알림" });
    await userEvent.click(bell);
    expect(await screen.findByText("알림을 불러오지 못했습니다.")).toBeInTheDocument();
    expect(isLoggedIn()).toBe(true); // 쓰던 화면이 그대로 남는다
  });

  it("바깥 주소가 와도 따라가지 않는다", async () => {
    const evil = item({ link: "https://evil.example.com/x", read: true });
    renderWithProviders(<NotificationBell />, { route: "/start" });
    mockFetch({ "/v1/notifications": { items: [evil], unread: 0, total: 1 } });
    await userEvent.click(await screen.findByRole("button", { name: "알림" }));
    const panel = await screen.findByRole("dialog", { name: "알림" });
    await userEvent.click(await within(panel).findByRole("button", { name: /지어낸 과제/ }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "알림" })).toBeNull());
    expect(document.querySelector("a[href^='https://evil']")).toBeNull();
  });
});

describe("한 탭에서 사람이 바뀔 때", () => {
  it("앞사람의 알림·메일 주소가 다음 사람에게 보이지 않는다", async () => {
    let who = "A";
    const routes = {
      "/healthz": { status: "ok", features: { notifications: true } },
      "/v1/notifications": () => ({ items: [item({ title: `${who} 의 알림` })], unread: 1, total: 1 }),
      "/v1/notifications/prefs": () =>
        who === "A" ? { ...PREFS, email: ADDRESS } : new Promise((resolve) => setTimeout(() => resolve({ ...PREFS, email: null }), 50)),
    };
    mockFetch(routes);
    const { qc } = renderWithProviders(<App />, { route: "/notifications/settings" });
    expect(await screen.findByLabelText("사내 업무메일 주소")).toHaveValue(ADDRESS);
    await userEvent.click(await screen.findByRole("button", { name: /안 읽은 알림 1건/ }));
    expect(await screen.findByText("A 의 알림")).toBeInTheDocument();

    act(() => clearSession()); // A 로그아웃
    await waitFor(() => expect(screen.queryByRole("button", { name: /알림/ })).toBeNull());
    expect(qc.getQueryCache().findAll({ queryKey: ["notifications"] }).filter((q) => q.state.data)).toEqual([]);

    who = "B";
    act(() => setSession("c2", "staff", "직원")); // 같은 탭에서 B 로그인
    await screen.findByRole("heading", { name: "알림 설정" });
    expect(screen.queryByDisplayValue(ADDRESS)).toBeNull(); // 응답이 오기 전에도 A 의 주소는 없다
    expect(screen.queryByText("A 의 알림")).toBeNull();
    await waitFor(() => expect(screen.getByLabelText("사내 업무메일 주소")).toHaveValue(""));
    await userEvent.click(await screen.findByRole("button", { name: /안 읽은 알림 1건/ }));
    expect(await screen.findByText("B 의 알림")).toBeInTheDocument();
    expect(screen.queryByText("A 의 알림")).toBeNull();
  });
});

describe("알림 설정", () => {
  it("이미 저장된 주소를 대문자로 다시 넣고 저장해도(바뀐 것 없음) 저장했다고 알리고 단추가 풀린다", async () => {
    const stored: NotifyPrefs = { ...PREFS, email: ADDRESS };
    open("/notifications/settings", { "/v1/notifications/prefs": stored });
    const input = await screen.findByLabelText("사내 업무메일 주소");
    await userEvent.clear(input);
    await userEvent.type(input, ADDRESS.toUpperCase());
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(screen.getByTestId("notify-save-status")).toHaveTextContent("저장했습니다."));
    expect(screen.getByLabelText("사내 업무메일 주소")).toHaveValue(ADDRESS);
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
  });

  it("치는 동안 저장하지 않고 [저장] 으로 저장한다 — 주소는 서버가 정규화한 값으로 바뀐다", async () => {
    const saved: NotifyPrefs = { ...PREFS, email: ADDRESS };
    const { calls, container } = open("/notifications/settings", {
      "/v1/notifications/prefs": (init?: RequestInit) => (init?.method === "PUT" ? saved : PREFS),
    });
    const input = await screen.findByLabelText("사내 업무메일 주소");
    const button = screen.getByRole("button", { name: "저장" });
    expect(button).toBeDisabled(); // 바꾼 것이 없다
    await userEvent.type(input, ` ${ADDRESS.toUpperCase()}`);
    expect(calls.filter((c) => c.init?.method === "PUT")).toEqual([]); // 치는 동안 요청 없음
    await expectNoA11yViolations(container);
    await userEvent.click(button);
    await waitFor(() => expect(screen.getByTestId("notify-save-status")).toHaveTextContent("저장했습니다."));
    const puts = calls.filter((c) => c.init?.method === "PUT");
    expect(puts).toHaveLength(1);
    expect(JSON.parse(String(puts[0]!.init!.body))).toEqual({ email: ADDRESS.toUpperCase(), mail_off: false });
    await waitFor(() => expect(screen.getByLabelText("사내 업무메일 주소")).toHaveValue(ADDRESS));
    expect(screen.getByText(/문서 내용·제목은 담기지 않습니다/)).toBeInTheDocument();
  });

  it("다른 도메인은 보내기 전에 안내하고, 서버가 거절해도 같은 안내를 보인다", async () => {
    const { calls } = open("/notifications/settings", {
      "/v1/notifications/prefs": (init?: RequestInit) =>
        init?.method === "PUT" ? problem(422, "사내 업무메일(@korail.com) 주소만 넣을 수 있습니다.") : PREFS,
    });
    const input = await screen.findByLabelText("사내 업무메일 주소");
    await userEvent.type(input, "fixture@example.com");
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("사내 업무메일(@korail.com) 주소만 넣을 수 있습니다.");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(calls.filter((c) => c.init?.method === "PUT")).toEqual([]);
    await userEvent.clear(input);
    await userEvent.type(input, ADDRESS); // 화면 검사는 지나지만 서버가 거절하는 경우
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("사내 업무메일(@korail.com) 주소만");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(1);
  });

  it("받지 않기를 켜고 저장한다", async () => {
    const start: NotifyPrefs = { ...PREFS, email: ADDRESS };
    const { calls } = open("/notifications/settings", {
      "/v1/notifications/prefs": (init?: RequestInit) => (init?.method === "PUT" ? { ...start, mail_off: true } : start),
    });
    const box = await screen.findByRole("checkbox", { name: /메일 알림 받지 않기/ });
    expect(box).not.toBeChecked();
    await userEvent.click(box);
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(screen.getByTestId("notify-save-status")).toHaveTextContent("저장했습니다."));
    const put = calls.find((c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put!.init!.body))).toEqual({ email: ADDRESS, mail_off: true });
    await waitFor(() => expect(screen.getByRole("checkbox", { name: /메일 알림 받지 않기/ })).toBeChecked());
  });

  it("메일이 준비되지 않았으면 그렇게 알린다", async () => {
    open("/notifications/settings", { "/v1/notifications/prefs": { ...PREFS, mail_ready: false } });
    expect(await screen.findByTestId("notify-mail-not-ready")).toHaveTextContent("메일 알림은 아직 준비되지 않았습니다.");
    expect(screen.getByLabelText("사내 업무메일 주소")).toBeInTheDocument(); // 주소는 미리 넣어 둘 수 있다
  });

  it("공용 계정·관리자에게는 주소 칸 대신 안내", async () => {
    setSession("c1", "guest", "공용 계정");
    const guest = open("/notifications/settings", { "/v1/notifications/prefs": { ...PREFS, can_mail: false, mail_ready: false } });
    expect(await screen.findByTestId("notify-no-mail-account")).toHaveTextContent("공용 계정은 메일 알림을 받지 않습니다.");
    expect(screen.queryByLabelText("사내 업무메일 주소")).toBeNull();
    expect(screen.queryByRole("button", { name: "저장" })).toBeNull();
    guest.unmount();
    vi.unstubAllGlobals();
    setSession("c1", "admin", "관리자");
    open("/notifications/settings", { "/v1/notifications/prefs": { ...PREFS, can_mail: false } });
    expect(await screen.findByTestId("notify-no-mail-account")).toHaveTextContent("관리자 알림 메일은 서버에 정해 둔 주소로 갑니다.");
  });

  it("로그인 전이면 로그인 창", () => {
    clearSession();
    const { calls } = open("/notifications/settings");
    expect(screen.queryByRole("heading", { name: "알림 설정" })).toBeNull();
    expect(calls.filter((c) => c.url.startsWith("/v1/notifications"))).toEqual([]);
  });
});

it("쓰던 것이 있는 화면에서는 알림을 눌러도 먼저 묻는다", async () => {
  function Writing() {
    const { asking, leave } = useLeaveGuard(true);
    return asking ? <button onClick={leave}>떠나기</button> : <p>쓰는 화면</p>;
  }
  mockFetch({ "/v1/notifications": { items: [SECOND], unread: 0, total: 1 } });
  renderWithProviders(<><NotificationBell /><Routes><Route path="/write" element={<Writing />} /><Route path="*" element={<p>다른 화면</p>} /></Routes></>, { route: "/write" });
  await userEvent.click(await screen.findByRole("button", { name: /^알림/ }));
  await userEvent.click(await screen.findByRole("button", { name: new RegExp(SECOND.title) }));
  expect(screen.queryByText("다른 화면")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "떠나기" }));
  expect(await screen.findByText("다른 화면")).toBeInTheDocument();
});
