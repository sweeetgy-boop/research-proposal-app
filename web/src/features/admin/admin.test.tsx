/** 관리자 화면 틀 (ADR 0093) — 탭 틀, "메일 설정 필요", 관리자 알림함, 권한별 표시. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { FeatureManifest } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, componentsOn } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { AdminOverview } from "./api";
import { feature } from "./feature";

const NAMES = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "FEEDBACK_EMAIL_TO"];
const NOTE = {
  id: "n-0123456789abcdef",
  kind: "feedback",
  kind_label: "오류·건의",
  title: "오류 또는 건의 — 초안 화면",
  link: "/admin?tab=feedback",
  created_at: new Date(Date.now() - 3 * 60_000).toISOString(),
  read: false,
};
const EMPTY: AdminOverview = {
  mail: { ready: false, admin_ready: false, missing: NAMES },
  notifications: { enabled: true, items: [], unread: 0, total: 0 },
  mail_failures: { count: 0, recent: [] },
  daily_jobs: [],
};
const BUSY: AdminOverview = {
  mail: { ready: true, admin_ready: true, missing: [] },
  notifications: { enabled: true, items: [NOTE, { ...NOTE, id: "n-fedcba9876543210", title: "읽은 건의", read: true }], unread: 1, total: 2 },
  mail_failures: {
    count: 2,
    recent: [{ at: new Date(Date.now() - 60 * 60_000).toISOString(), kind_label: "기한", to_admin: false, error_label: "메일 서버가 응답하지 않았습니다", final: true, note_label: "다시 보냈으나 실패했습니다" }],
  },
  daily_jobs: [{ label: "기한 알림", date: "2026-12-19", status_label: "완료" }],
};

const Usage = () => <p>사용 실적 표</p>;
const Broken = () => {
  throw new Error("탭 오류");
};
const EXTRA: FeatureManifest[] = [
  { id: "usage", adminTabs: [{ id: "usage", label: "사용 실적", element: Usage, order: 20 }] },
  { id: "feedback", adminTabs: [{ id: "feedback", label: "오류·건의", lazy: () => Promise.resolve({ default: Broken }), order: 10 }] },
];
const REG = buildRegistry([feature, ...EXTRA]);

function App({ registry = REG }: { registry?: typeof REG }) {
  return (
    <RegistryProvider registry={registry}>
      <header>
        {componentsOn(registry.topBarItems).map(({ key, Component }) => (
          <Component key={key} />
        ))}
      </header>
      <main>
        <Routes>
          {featureRoutes(registry.routes)}
          <Route path="*" element={<p>다른 화면</p>} />
        </Routes>
      </main>
    </RegistryProvider>
  );
}

type Routes_ = Parameters<typeof mockFetch>[0];
function open(route: string, routes: Routes_ = {}, registry = REG) {
  const fetched = mockFetch({ "/healthz": { status: "ok", features: { admin: true } }, "/v1/admin/overview": EMPTY, ...routes });
  return { ...fetched, ...renderWithProviders(<App registry={registry} />, { route }) };
}

beforeEach(() => setSession("c1", "admin", "관리자"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("진입점 — 관리자에게만", () => {
  it("관리자 토큰으로 로그인하면 위쪽 막대에 관리자 화면 링크", async () => {
    open("/", { "/v1/admin/overview": BUSY });
    const link = await screen.findByRole("link", { name: "관리자 화면, 안 읽은 관리자 알림 1건" });
    expect(link).toHaveAttribute("href", "/admin");
    expect(screen.getByTestId("admin-unread-dot")).toBeInTheDocument();
  });

  it.each([
    ["staff", "직원"],
    ["guest", "공용 계정"],
  ])("%s 에게는 보이지 않고 관리자 API 도 부르지 않는다", (kind, label) => {
    setSession("c1", kind, label);
    const { calls } = open("/");
    expect(screen.queryByRole("link", { name: /관리자 화면/ })).toBeNull();
    expect(calls.filter((c) => c.url.startsWith("/v1/admin"))).toEqual([]);
  });

  it("로그인 전에도 보이지 않는다", () => {
    clearSession();
    const { calls } = open("/");
    expect(screen.queryByRole("link", { name: /관리자 화면/ })).toBeNull();
    expect(calls.filter((c) => c.url.startsWith("/v1/"))).toEqual([]);
  });

  it("사번 계정이 주소를 직접 쳐도 안내만 보인다", async () => {
    setSession("c1", "staff", "직원");
    const { calls } = open("/admin");
    expect(await screen.findByTestId("access-admin")).toHaveTextContent("관리자만 볼 수 있는 화면입니다.");
    expect(calls.filter((c) => c.url.startsWith("/v1/admin"))).toEqual([]);
  });
});

describe("관리자 화면", () => {
  it("메일 설정이 없으면 '메일 설정 필요' 와 빠진 항목의 이름을 보인다", async () => {
    const { container } = open("/admin");
    const banner = await screen.findByTestId("mail-needed");
    expect(banner).toHaveTextContent("메일 설정 필요");
    expect(banner).toHaveTextContent("메일은 보내지 않고 앱 안 알림만 보냅니다.");
    const names = within(screen.getByRole("list", { name: "빠진 메일 설정 항목" })).getAllByRole("listitem");
    expect(names.map((n) => n.textContent)).toEqual(NAMES);
    expect(screen.getByText("관리자 알림이 없습니다.")).toBeInTheDocument();
    expect(screen.getByText("실패한 메일이 없습니다.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "하루 한 번 보내는 알림" })).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("관리자 주소만 없으면 그렇게 알린다", async () => {
    open("/admin", { "/v1/admin/overview": { ...EMPTY, mail: { ready: true, admin_ready: false, missing: ["FEEDBACK_EMAIL_TO"] } } });
    const banner = await screen.findByTestId("mail-needed");
    expect(banner).toHaveTextContent("직원 알림 메일은 나가지만");
    expect(banner).toHaveTextContent("FEEDBACK_EMAIL_TO");
    expect(banner).not.toHaveTextContent("SMTP_HOST");
  });

  it("탭은 기능이 더한 순서대로 — 기본 탭은 알림·설정, 주소의 tab 으로 고른다", async () => {
    open("/admin", { "/v1/admin/overview": BUSY });
    const tabs = await screen.findAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["알림·설정", "오류·건의", "사용 실적"]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByTestId("mail-ready")).toHaveTextContent("메일을 보낼 수 있습니다");
    await userEvent.click(screen.getByRole("tab", { name: "사용 실적" }));
    expect(await screen.findByText("사용 실적 표")).toBeInTheDocument();
    expect(screen.queryByTestId("mail-ready")).toBeNull();
  });

  it("탭 하나가 깨져도 화면 틀과 다른 탭은 남는다", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
    open("/admin?tab=feedback");
    expect(await screen.findByTestId("screen-failed")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "관리자 화면" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "알림·설정" }));
    expect(await screen.findByTestId("mail-needed")).toBeInTheDocument();
    quiet.mockRestore();
  });

  it("서버가 끈 기능의 탭은 보이지 않는다", async () => {
    mockFetch({ "/healthz": { status: "ok", features: { admin: true, usage: false } }, "/v1/admin/overview": EMPTY });
    renderWithProviders(<App />, { route: "/admin" });
    await screen.findByTestId("mail-needed");
    await waitFor(() => expect(screen.queryByRole("tab", { name: "사용 실적" })).toBeNull());
    expect(screen.getByRole("tab", { name: "오류·건의" })).toBeInTheDocument();
  });

  it("관리자 알림함 — 읽음 표시, 실패 기록·하루 한 번 보내는 알림은 이름으로만", async () => {
    const { calls } = open("/admin", {
      "/v1/admin/overview": BUSY,
      [`/v1/admin/notifications/${NOTE.id}/read`]: { ok: true, unread: 0 },
      "/v1/admin/notifications/read-all": { marked: 1, unread: 0 },
    });
    const inbox = await screen.findByRole("region", { name: /관리자 알림함/ });
    expect(inbox).toHaveTextContent("안 읽음 1건");
    expect(within(inbox).getByRole("link", { name: /오류 또는 건의 — 초안 화면/ })).toHaveAttribute("href", "/admin?tab=feedback");
    await userEvent.click(within(inbox).getByRole("button", { name: /^읽음/ }));
    await waitFor(() => expect(calls.some((c) => c.url === `/v1/admin/notifications/${NOTE.id}/read` && c.init?.method === "POST")).toBe(true));
    await userEvent.click(within(inbox).getByRole("button", { name: "모두 읽음" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/admin/notifications/read-all")).toBe(true));

    const failures = screen.getByRole("region", { name: /메일 실패 기록/ });
    expect(failures).toHaveTextContent("2건");
    expect(failures).toHaveTextContent("직원 알림(기한)");
    expect(failures).toHaveTextContent("메일 서버가 응답하지 않았습니다");
    expect(failures).toHaveTextContent("다시 보냈으나 실패했습니다");
    expect(failures).toHaveTextContent("받는 주소와 메일 내용은 기록하지 않습니다.");
    const jobs = screen.getByRole("region", { name: "하루 한 번 보내는 알림" });
    expect(jobs).toHaveTextContent("기한 알림");
    expect(jobs).toHaveTextContent("2026-12-19 · 완료");
  });

  it("시험 알림 — 결과 문구를 그대로 보인다", async () => {
    const { calls } = open("/admin", {
      "/v1/admin/notifications/test": { stored: true, mailed: true, message: "메일을 보내는 중입니다 — 실패하면 아래 메일 실패 기록에 남습니다." },
    });
    await userEvent.click(await screen.findByRole("button", { name: "시험 알림 보내기" }));
    expect(await screen.findByText("메일을 보내는 중입니다 — 실패하면 아래 메일 실패 기록에 남습니다.")).toBeInTheDocument();
    expect(calls.filter((c) => c.url === "/v1/admin/notifications/test")).toHaveLength(1);
  });

  it("알림 기능이 꺼져 있으면 그렇게 알리고 시험 알림은 막는다", async () => {
    open("/admin", { "/v1/admin/overview": { ...EMPTY, notifications: { enabled: false, items: [], unread: 0, total: 0 } } });
    expect(await screen.findByText("알림 기능이 꺼져 있습니다.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "시험 알림 보내기" })).toBeDisabled();
  });

  it("불러오지 못하면 오류 안내와 다시 시도", async () => {
    open("/admin", { "/v1/admin/overview": () => problem(403, "관리자만 쓸 수 있습니다.") });
    expect(await screen.findByRole("alert")).toHaveTextContent("관리자만 쓸 수 있습니다.");
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeInTheDocument();
  });
});

it("사진 점검의 마지막 결과를 보인다 — 꺼져 있으면 칸이 없다", async () => {
  const line = "2027년 1월 3일 04:31 · 사진 12장 · 이상 없음";
  const { unmount } = open("/admin", { "/v1/admin/overview": { ...EMPTY, photo_check: line } });
  expect(await screen.findByRole("heading", { name: "사진 점검" })).toBeInTheDocument();
  expect(screen.getByText(line)).toBeInTheDocument();
  unmount();
  open("/admin", { "/v1/admin/overview": { ...EMPTY, photo_check: null } });
  expect(await screen.findByRole("heading", { name: /관리자 알림함/ })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "사진 점검" })).toBeNull();
});
