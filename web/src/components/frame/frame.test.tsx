/** 화면 틀 — 경로 표시 규칙, 사이드바(메뉴·건수·로그인 종류·공용 계정 안내), 좁은 화면 접는 메뉴. axe 0. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import { Layout } from "@/components/Layout";
import { crumbsFor } from "./crumbs";
import runsFx from "@/test/fixtures/runs.json";

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("경로 표시 crumbsFor", () => {
  const labels = (p: string, t?: string) => crumbsFor(p, t).map((c) => c.label);
  it("홈·새 제안서·내 과제·제안서 안(제목·단계)", () => {
    expect(labels("/")).toEqual(["Research Studio", "연구작업실"]);
    expect(labels("/new")).toEqual(["Research Studio", "연구작업실", "새 제안서", "① 아이디어 입력"]);
    expect(labels("/new/precheck")).toEqual(["Research Studio", "연구작업실", "새 제안서", "② 유사과제 확인"]);
    expect(labels("/projects")).toEqual(["Research Studio", "연구작업실", "내 과제"]);
    expect(labels("/projects/p-abc")).toEqual(["Research Studio", "연구작업실", "내 과제", "과제 폴더"]);
    expect(labels("/runs/abc/draft", "궤도 보수 우선순위")).toEqual(["Research Studio", "연구작업실", "내 과제", "궤도 보수 우선순위", "③ 초안 보기"]);
    expect(labels("/runs/abc/edit", "")).toEqual(["Research Studio", "연구작업실", "내 과제", "제목 미정", "④ 직접 수정"]);
    expect(labels("/runs/abc/finalize", "x").at(-1)).toBe("⑥ 최종 마무리");
    expect(labels("/sources")).toEqual(["Research Studio", "연구작업실", "자료 현황"]);
  });
  it("마지막 칸은 링크가 없고, 제안서 제목 칸은 그 제안서로, 목록 칸은 내 과제로", () => {
    const c = crumbsFor("/runs/abc/draft", "t");
    expect(c.at(-1)?.to).toBeUndefined();
    expect(c.at(-2)?.to).toBe("/runs/abc");
    expect(c.at(-3)).toEqual({ label: "내 과제", to: "/projects" });
  });
  it("서버가 과제 폴더를 껐으면 목록 칸은 종전 내 제안서", () => {
    const off = { features: { projects: false } };
    expect(crumbsFor("/runs/abc/draft", "t", off).at(-3)).toEqual({ label: "내 제안서", to: "/runs" });
    expect(crumbsFor("/runs", null, off).map((c) => c.label)).toEqual(["Research Studio", "연구작업실", "내 제안서"]);
    // 켜져 있으면(스위치 칸이 없는 옛 서버 포함) 내 과제
    expect(crumbsFor("/runs/abc/draft", "t", { features: { projects: true } }).at(-3)?.to).toBe("/projects");
    expect(crumbsFor("/runs/abc/draft", "t", { features: null }).at(-3)?.to).toBe("/projects");
  });
});

describe("위쪽 경로 표시(화면)", () => {
  const run = { run_id: "abc", status: "drafted", title: "시험 제목" };
  const crumbsNav = () => screen.getByRole("navigation", { name: "현재 위치" });

  it("제안서 안의 목록 칸 — 과제 폴더가 켜져 있으면 내 과제, 서버가 껐으면 내 제안서 (스위치를 넘겨받는다)", async () => {
    setSession("c1", "staff", "직원");
    mockFetch({ "/healthz": { status: "ok", features: { projects: true } }, "/v1/runs/abc": run, "/v1/projects": { projects: [], stages: [] } });
    const on = renderWithProviders(<Layout />, { route: "/runs/abc/draft" });
    expect(await within(crumbsNav()).findByRole("link", { name: "내 과제" })).toHaveAttribute("href", "/projects");
    expect(within(crumbsNav()).queryByRole("link", { name: "내 제안서" })).toBeNull();
    on.unmount();

    mockFetch({ "/healthz": { status: "ok", features: { projects: false } }, "/v1/runs/abc": run, "/v1/runs": { runs: [] } });
    renderWithProviders(<Layout />, { route: "/runs/abc/draft" });
    expect(await within(crumbsNav()).findByRole("link", { name: "내 제안서" })).toHaveAttribute("href", "/runs");
    expect(within(crumbsNav()).queryByRole("link", { name: "내 과제" })).toBeNull();
  });
});

describe("사이드바", () => {
  it("로그인 전: 메뉴·로그인 단추, 건수 없음, API(과제·제안서) 부르지 않음 (axe 0)", async () => {
    const { calls } = mockFetch({ "/healthz": { status: "ok" } });
    const { container } = renderWithProviders(<Layout />, { route: "/" });
    const nav = screen.getByRole("navigation", { name: "주 메뉴" });
    for (const name of ["연구작업실", "새 제안서", "내 과제", "작성 가이드", "자료 현황"]) expect(within(nav).getByRole("link", { name })).toBeInTheDocument();
    // 아직 없는 기능의 메뉴와 항목이 없는 묶음(연구정보실)은 보이지 않는다
    expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual(["연구작업실", "새 제안서", "내 과제", "작성 가이드", "자료 현황"]);
    for (const name of ["내 제안서", "연구정보실", "제안서 검토", "문서 다듬기", "특허 문서", "연구동향보고서", "성과 홍보문", "오류·건의"]) expect(screen.queryByText(name)).toBeNull();
    expect(within(nav).getByRole("link", { name: "연구작업실" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("group", { name: "로그인 전" })).toBeInTheDocument();
    expect(screen.getByText("제안서는 연구원 서버에 저장됩니다.")).toBeInTheDocument();
    await expectNoA11yViolations(container);
    expect(calls.some((c) => c.url.includes("/v1/runs") || c.url.includes("/v1/projects"))).toBe(false);
  });

  it("로그인 뒤: 내 과제 건수, 로그인 종류, 선택 메뉴 aria-current", async () => {
    setSession("c1", "staff", "직원");
    const projects = [{ id: "p-aaaaaaaaaaaa" }, { id: "p-bbbbbbbbbbbb" }, { id: "p-cccccccccccc" }];
    const { calls } = mockFetch({ "/healthz": { status: "ok" }, "/v1/projects": { projects, stages: [] } });
    const { container } = renderWithProviders(<Layout />, { route: "/projects/p-aaaaaaaaaaaa" });
    const nav = screen.getByRole("navigation", { name: "주 메뉴" });
    const mine = within(nav).getByRole("link", { name: /내 과제/ });
    expect(mine).toHaveAttribute("aria-current", "true"); // 과제 폴더 안에서도 내 과제가 선택돼 있다
    expect(mine).toHaveAttribute("href", "/projects");
    await waitFor(() => expect(within(mine).getByLabelText("3건")).toBeInTheDocument());
    expect(calls.some((c) => c.url.includes("/v1/runs"))).toBe(false); // 제안서 목록은 부르지 않는다
    expect(screen.getByRole("group", { name: "로그인 종류: 직원" })).toBeInTheDocument();
    expect(screen.queryByText("공용 계정의 제안서는 함께 쓰는 사람에게 보입니다.")).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("서버가 과제 폴더를 껐으면 그 자리에 종전 내 제안서(건수 포함)가 돌아온다", async () => {
    setSession("c1", "staff", "직원");
    const { calls } = mockFetch({ "/healthz": { status: "ok", features: { projects: false } }, "/v1/runs": runsFx, "/v1/projects": { projects: [], stages: [] } });
    renderWithProviders(<Layout />, { route: "/runs" });
    const nav = screen.getByRole("navigation", { name: "주 메뉴" });
    const mine = await within(nav).findByRole("link", { name: /내 제안서/ });
    expect(mine).toHaveAttribute("href", "/runs");
    expect(mine).toHaveAttribute("aria-current", "page");
    expect(within(nav).queryByRole("link", { name: /내 과제/ })).toBeNull();
    await waitFor(() => expect(within(mine).getByLabelText(`${runsFx.runs.length}건`)).toBeInTheDocument());
    expect(within(nav).getAllByRole("link").map((a) => a.querySelector("span")?.textContent)).toEqual(["연구작업실", "새 제안서", "내 제안서", "작성 가이드", "자료 현황"]);
    expect(calls.filter((c) => c.url === "/healthz")).toHaveLength(1);
  });

  it("공용 계정이면 함께 쓰는 사람에게 보인다는 안내", async () => {
    setSession("c3", "guest", "공용 계정");
    mockFetch({ "/healthz": { status: "ok" }, "/v1/runs": { runs: [] }, "/v1/projects": { projects: [], stages: [] } });
    renderWithProviders(<Layout />, { route: "/" });
    expect(screen.getByText("공용 계정의 제안서는 함께 쓰는 사람에게 보입니다.")).toBeInTheDocument();
  });
});

describe("좁은 화면 메뉴", () => {
  it("메뉴 열기 → 대화상자 안 메뉴, 닫기", async () => {
    mockFetch({ "/healthz": { status: "ok" } });
    const { container } = renderWithProviders(<Layout />, { route: "/" });
    const btn = screen.getByRole("button", { name: "메뉴 열기" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(btn);
    const menu = await screen.findByRole("dialog", { name: "메뉴" });
    const nav = within(menu).getByRole("navigation", { name: "주 메뉴(접는 메뉴)" });
    expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual(["연구작업실", "새 제안서", "내 과제", "작성 가이드", "자료 현황"]);
    await expectNoA11yViolations(container);
    await userEvent.click(within(menu).getByRole("button", { name: "메뉴 닫기" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "메뉴 열기" })).toHaveAttribute("aria-expanded", "false"));
  });
});
