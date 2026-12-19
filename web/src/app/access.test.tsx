/** 접근 제어 부품과 등록된 화면 — 종류별 안내(오류 화면 아님), 서버가 끈 기능, 나눠 받는 화면, 경로 표시 (ADR 0091). */
import { act, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { clearSession, setSession } from "@/auth/session";
import { Layout } from "@/components/Layout";
import { crumbsFor } from "@/components/frame/crumbs";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import { ADMIN_ONLY_NOTICE, FEATURE_OFF_NOTICE, SCREEN_FAILED_NOTICE, STAFF_ONLY_NOTICE } from "./access";
import { useCrumbTitle } from "./crumbTitle";
import type { FeatureManifest } from "./feature";
import { RegistryProvider } from "./RegistryProvider";
import { buildRegistry } from "./registry";
import { featureRoutes } from "./routes";
import { FEATURE_WAIT_MS } from "./useFeatures";

const ReviewList = () => <h1>타당성 검토서 목록</h1>;
const AdminHome = () => <h1>관리자 화면</h1>;
const Trends = () => <h1>연구동향보고서 화면</h1>;
const Notice = () => <h1>공지</h1>;
function Folder() {
  useCrumbTitle("시험용 과제 가");
  return <h1>과제 폴더 화면</h1>;
}

const MANIFESTS: FeatureManifest[] = [
  { id: "proposal-new", menu: { slot: "new", to: "/new", label: "새 제안서" } },
  {
    id: "projects",
    menu: { slot: "projects", to: "/projects", label: "내 과제" },
    routes: [
      { path: "/projects", auth: "login", crumb: "내 과제", element: Folder },
      { path: "/projects/:id", auth: "login", crumb: "과제 폴더", element: Folder },
    ],
  },
  {
    id: "feasibility",
    menu: { slot: "review", to: "/feasibility", label: "제안서 검토", staffOnly: true },
    routes: [
      { path: "/feasibility", auth: "staff", crumb: "제안서 검토", element: ReviewList },
      { path: "/feasibility/:id", auth: "staff", crumb: (p) => `검토서 ${p.id}`, element: ReviewList },
    ],
  },
  {
    id: "trends",
    menu: { slot: "trends", to: "/trends", label: "연구동향보고서" },
    // 화면 코드는 나눠 받는다
    routes: [{ path: "/trends", auth: "login", crumb: "연구동향보고서", lazy: () => Promise.resolve({ default: Trends }) }],
  },
  { id: "admin", routes: [{ path: "/admin", auth: "admin", crumb: "관리자", element: AdminHome }] },
  { id: "notice", routes: [{ path: "/notice", auth: "public", crumb: "공지", element: Notice }] },
];
const REG = buildRegistry(MANIFESTS);

function MiniApp() {
  return (
    <RegistryProvider registry={REG}>
      <Routes>
        <Route element={<Layout />}>
          {featureRoutes(REG.routes)}
          <Route path="*" element={<p>없는 주소</p>} />
        </Route>
      </Routes>
    </RegistryProvider>
  );
}

/** features: 서버 `/healthz features` (없으면 그 칸이 없는 지금 서버) */
function open(route: string, features?: Record<string, boolean>) {
  mockFetch({ "/healthz": features ? { status: "ok", features } : { status: "ok" } });
  return renderWithProviders(<MiniApp />, { route });
}

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("사번 계정 전용 화면 (auth: staff)", () => {
  it("로그인 전이면 다른 보호 화면처럼 그 자리에 로그인 창", async () => {
    open("/feasibility");
    expect(await screen.findByRole("heading", { name: "로그인이 필요한 화면입니다" })).toBeInTheDocument();
    expect(screen.queryByText("타당성 검토서 목록")).toBeNull();
    expect(screen.queryByText(STAFF_ONLY_NOTICE)).toBeNull();
  });

  it("공용 계정이 주소로 들어오면 안내 — 오류 화면이 아니고 화면 내용은 그리지 않는다 (axe 0)", async () => {
    setSession("c3", "guest", "공용 계정");
    const { container } = open("/feasibility");
    const notice = await screen.findByTestId("access-staff");
    expect(within(notice).getByRole("heading", { name: "사번 계정으로 로그인하면 쓸 수 있습니다." })).toBeInTheDocument();
    expect(within(notice).getByText("현재 로그인: 공용 계정")).toBeInTheDocument();
    expect(within(notice).getByRole("link", { name: "연구작업실로" })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText("타당성 검토서 목록")).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("사번 계정과 관리자는 화면을 본다", async () => {
    setSession("c1", "staff", "직원");
    const staff = open("/feasibility");
    expect(await screen.findByRole("heading", { name: "타당성 검토서 목록" })).toBeInTheDocument();
    staff.unmount();
    setSession("c0", "admin", "관리자");
    open("/feasibility/d-1");
    expect(await screen.findByRole("heading", { name: "타당성 검토서 목록" })).toBeInTheDocument();
  });
});

describe("관리자 화면 (auth: admin)", () => {
  it("사번 계정·공용 계정에는 안내, 관리자 토큰 로그인만 화면", async () => {
    setSession("c1", "staff", "직원");
    const staff = open("/admin");
    expect(within(await screen.findByTestId("access-admin")).getByRole("heading", { name: ADMIN_ONLY_NOTICE })).toBeInTheDocument();
    expect(screen.queryByText("관리자 화면")).toBeNull();
    staff.unmount();
    setSession("c3", "guest", "공용 계정");
    const guest = open("/admin");
    expect(await screen.findByTestId("access-admin")).toBeInTheDocument();
    guest.unmount();
    setSession("c0", "admin", "관리자");
    open("/admin");
    expect(await screen.findByRole("heading", { name: "관리자 화면" })).toBeInTheDocument();
  });
});

describe("그 밖의 종류", () => {
  it("public 은 로그인 전에도, login 은 공용 계정도 본다", async () => {
    const pub = open("/notice");
    expect(await screen.findByRole("heading", { name: "공지" })).toBeInTheDocument();
    pub.unmount();
    setSession("c3", "guest", "공용 계정");
    open("/trends");
    expect(await screen.findByRole("heading", { name: "연구동향보고서 화면" })).toBeInTheDocument(); // 나눠 받은 화면
  });

  it("서버가 끈 기능의 주소는 안내만 — 켜진 다른 기능은 그대로", async () => {
    setSession("c1", "staff", "직원");
    const off = open("/trends", { trends: false });
    expect(within(await screen.findByTestId("feature-off")).getByRole("heading", { name: FEATURE_OFF_NOTICE })).toBeInTheDocument();
    expect(screen.queryByText("연구동향보고서 화면")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull(); // 오류 화면이 아니다
    off.unmount();
    open("/feasibility", { trends: false });
    expect(await screen.findByRole("heading", { name: "타당성 검토서 목록" })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("연구정보실")).toBeNull()); // 스위치가 도착한 뒤에도 켜진 기능은 그대로
    expect(screen.getByRole("heading", { name: "타당성 검토서 목록" })).toBeInTheDocument();
  });

  it("등록되지 않은 주소는 등록 틀이 건드리지 않는다", () => {
    open("/nowhere");
    expect(screen.getByText("없는 주소")).toBeInTheDocument();
  });
});

describe("서버 기능 스위치를 받는 동안", () => {
  /** `/healthz` 응답을 시험이 쥐고 있다가 푼다 */
  function held() {
    let release: (body: unknown) => void = () => undefined;
    const gate = new Promise<unknown>((resolve) => {
      release = resolve;
    });
    const fetched = mockFetch({ "/healthz": () => gate });
    return { release, fetched };
  }
  const healthCalls = (calls: { url: string }[]) => calls.filter((c) => c.url === "/healthz").length;

  it("응답 전에는 뼈대만 — 꺼진 기능의 화면은 한 번도 그려지지 않는다", async () => {
    setSession("c1", "staff", "직원");
    const { release, fetched } = held();
    renderWithProviders(<MiniApp />, { route: "/trends" });
    await waitFor(() => expect(healthCalls(fetched.calls)).toBe(1));
    expect(screen.queryByText("연구동향보고서 화면")).toBeNull(); // 아직 모른다 — 그리지 않는다
    expect(screen.queryByTestId("feature-off")).toBeNull();
    release({ status: "ok", features: { trends: false } });
    expect(await screen.findByTestId("feature-off")).toBeInTheDocument();
    expect(screen.queryByText("연구동향보고서 화면")).toBeNull();
    expect(healthCalls(fetched.calls)).toBe(1); // 화면 하단 버전·알림 띠와 같은 한 번
  });

  it("켜진 기능은 응답이 오면 그린다", async () => {
    setSession("c1", "staff", "직원");
    const { release, fetched } = held();
    renderWithProviders(<MiniApp />, { route: "/feasibility" });
    await waitFor(() => expect(healthCalls(fetched.calls)).toBe(1));
    expect(screen.queryByText("타당성 검토서 목록")).toBeNull();
    release({ status: "ok", features: { trends: false } });
    expect(await screen.findByRole("heading", { name: "타당성 검토서 목록" })).toBeInTheDocument();
    expect(healthCalls(fetched.calls)).toBe(1);
  });

  it("조회가 실패하면 전부 켜진 것으로 보고 그린다 (종전과 같다)", async () => {
    setSession("c1", "staff", "직원");
    const fetched = mockFetch({ "/healthz": () => new Response("down", { status: 503 }) });
    renderWithProviders(<MiniApp />, { route: "/trends" });
    expect(await screen.findByRole("heading", { name: "연구동향보고서 화면" })).toBeInTheDocument();
    expect(healthCalls(fetched.calls)).toBe(1); // 다시 묻지 않는다
  });

  it("응답이 오지 않아도 3초 뒤에는 켜진 것으로 보고 그린다 — 끝없이 뼈대로 남지 않는다", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      setSession("c1", "staff", "직원");
      const { release, fetched } = held();
      renderWithProviders(<MiniApp />, { route: "/trends" });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(FEATURE_WAIT_MS - 200);
      });
      expect(screen.queryByText("연구동향보고서 화면")).toBeNull(); // 아직 기다린다
      await act(async () => {
        await vi.advanceTimersByTimeAsync(400);
      });
      expect(await screen.findByRole("heading", { name: "연구동향보고서 화면" })).toBeInTheDocument();
      expect(healthCalls(fetched.calls)).toBe(1); // 다시 묻지 않는다 — 조회는 여전히 한 번
      // 늦게라도 답이 오면 그 스위치를 따른다
      release({ status: "ok", features: { trends: false } });
      expect(await screen.findByTestId("feature-off")).toBeInTheDocument();
      expect(screen.queryByText("연구동향보고서 화면")).toBeNull();
      expect(healthCalls(fetched.calls)).toBe(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("응답에 features 칸이 없는 옛 서버도 전부 켜진 것으로 본다", async () => {
    setSession("c1", "staff", "직원");
    open("/trends");
    expect(await screen.findByRole("heading", { name: "연구동향보고서 화면" })).toBeInTheDocument();
  });
});

describe("화면이 실패했을 때", () => {
  const Broken = (): never => {
    throw new Error("사용자 글이 섞인 오류 문구");
  };
  const Fine = () => <h1>다른 화면</h1>;
  const REG_BROKEN = buildRegistry([
    { id: "broken", routes: [{ path: "/broken", auth: "public", crumb: "깨진 화면", element: Broken }] },
    { id: "missing", routes: [{ path: "/missing", auth: "public", crumb: "없는 코드", lazy: () => Promise.reject(new Error("chunk 404")) }] },
    { id: "fine", routes: [{ path: "/fine", auth: "public", crumb: "다른 화면", element: Fine }] },
  ]);
  function BrokenApp() {
    return (
      <RegistryProvider registry={REG_BROKEN}>
        <Routes>
          <Route element={<Layout />}>{featureRoutes(REG_BROKEN.routes)}</Route>
        </Routes>
      </RegistryProvider>
    );
  }

  it.each(["/broken", "/missing"])("%s — 화면 틀은 남고 그 자리에 안내만 (오류 문구는 내보내지 않는다)", async (route) => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
    mockFetch({ "/healthz": { status: "ok" } });
    const { container } = renderWithProviders(<BrokenApp />, { route });
    const notice = await screen.findByTestId("screen-failed");
    expect(within(notice).getByRole("heading", { name: SCREEN_FAILED_NOTICE })).toBeInTheDocument();
    expect(within(notice).getByRole("link", { name: "연구작업실로" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("navigation", { name: "주 메뉴" })).toBeInTheDocument(); // 메뉴·위쪽 막대는 그대로
    expect(screen.getByRole("navigation", { name: "현재 위치" })).toBeInTheDocument();
    expect(container.textContent).not.toContain("사용자 글이 섞인 오류 문구");
    expect(container.textContent).not.toContain("chunk 404");
    quiet.mockRestore();
  });
});

describe("경로 표시", () => {
  const labels = (path: string, title?: string | null) => crumbsFor(path, null, { registry: REG, title }).map((c) => c.label);

  it("등록된 화면 — 묶음 › 그 기능의 메뉴 › 화면", () => {
    expect(labels("/trends")).toEqual(["Research Studio", "연구정보실", "연구동향보고서"]);
    expect(labels("/feasibility")).toEqual(["Research Studio", "연구작업실", "제안서 검토"]);
    expect(labels("/feasibility/d-7")).toEqual(["Research Studio", "연구작업실", "제안서 검토", "검토서 d-7"]);
    expect(labels("/admin")).toEqual(["Research Studio", "연구작업실", "관리자"]);
    const trail = crumbsFor("/feasibility/d-7", null, { registry: REG });
    expect(trail.map((c) => c.to)).toEqual(["/", "/", "/feasibility", undefined]);
    expect(crumbsFor("/trends", null, { registry: REG })[1]).toEqual({ label: "연구정보실", to: "/trends" });
  });

  it("화면이 정한 제목이 마지막 칸을 바꾼다", () => {
    expect(labels("/projects/p-1")).toEqual(["Research Studio", "연구작업실", "내 과제", "과제 폴더"]);
    expect(labels("/projects/p-1", "시험용 과제 가")).toEqual(["Research Studio", "연구작업실", "내 과제", "시험용 과제 가"]);
  });

  it("제안서 안의 목록 칸은 과제·제안서 목록 자리를 차지한 메뉴를 따른다", () => {
    const trail = crumbsFor("/runs/abc/draft", "시험 제목", { registry: REG });
    expect(trail.map((c) => c.label)).toEqual(["Research Studio", "연구작업실", "내 과제", "시험 제목", "③ 초안 보기"]);
    expect(trail[2]!.to).toBe("/projects");
  });

  it("화면에서 useCrumbTitle 을 부르면 위쪽 막대에 그 제목이 보인다", async () => {
    setSession("c1", "staff", "직원");
    open("/projects/p-1");
    const crumbs = screen.getByRole("navigation", { name: "현재 위치" });
    await waitFor(() => expect(within(crumbs).getByText("시험용 과제 가")).toHaveAttribute("aria-current", "page"));
    expect(within(crumbs).getByRole("link", { name: "내 과제" })).toHaveAttribute("href", "/projects");
    expect(within(crumbs).queryByText("과제 폴더")).toBeNull();
  });
});
