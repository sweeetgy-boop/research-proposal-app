/** 왼쪽 메뉴(사이드바·접는 메뉴) — 가짜 기능을 넣어 "기능이 생기면 메뉴가 보인다", 사번 계정 전용, 서버 스위치,
 *  접기·펴기(새로 고쳐도 유지), 현재 위치 표시, 동작 항목, 떠 있는 버튼을 본다 (ADR 0091). */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { Layout } from "@/components/Layout";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import type { FeatureManifest, MenuActionContext } from "./feature";
import { reloadMenuCollapse } from "./menuCollapse";
import { RegistryProvider } from "./RegistryProvider";
import { buildRegistry } from "./registry";

const Screen = () => null;
const page = (path: string) => ({ path, auth: "login" as const, crumb: path, element: Screen });
const onFeedback = vi.fn<(ctx: MenuActionContext) => void>();

const CORE: FeatureManifest[] = [
  { id: "proposal-new", menu: { slot: "new", to: "/new", label: "새 제안서" } },
  { id: "projects", menu: { slot: "projects", to: "/projects", label: "내 과제", useCount: () => 3 } },
  { id: "guide", menu: { slot: "guide", to: "/guide", label: "작성 가이드" } },
  { id: "sources", menu: { slot: "sources", to: "/sources", label: "자료 현황" } },
];
const LATER: FeatureManifest[] = [
  { id: "feasibility", menu: { slot: "review", to: "/feasibility", label: "제안서 검토", staffOnly: true }, routes: [page("/feasibility"), page("/feasibility/:id")] },
  { id: "refine", menu: { slot: "refine", to: "/refine", label: "문서 다듬기" } },
  { id: "patents", menu: { slot: "patents", to: "/patents", label: "특허 문서" } },
  { id: "trends", menu: { slot: "trends", to: "/trends", label: "연구동향보고서" }, routes: [page("/trends")] },
  { id: "promo", menu: { slot: "promo", to: "/promo", label: "성과 홍보문" } },
  { id: "feedback", menu: { slot: "feedback", label: "오류·건의", onSelect: onFeedback } },
];
const FULL = [...LATER, ...CORE]; // 등록 순서와 무관하게 자리 순서대로 보여야 한다

function renderFrame(manifests: FeatureManifest[], { route = "/", health = { status: "ok" } as object } = {}) {
  const fetched = mockFetch({ "/healthz": health });
  const view = renderWithProviders(
    <RegistryProvider registry={buildRegistry(manifests)}>
      <Layout />
    </RegistryProvider>,
    { route },
  );
  return { ...fetched, ...view };
}

const mainNav = () => screen.getByRole("navigation", { name: "주 메뉴" });
/** 메뉴에 보이는 것(링크·동작 단추)의 글자 — 접기 단추는 뺀다 */
function shown(nav: HTMLElement): string[] {
  return [...nav.querySelectorAll<HTMLElement>("a, button:not([aria-expanded])")]
    .filter((el) => !el.closest("[hidden]"))
    .map((el) => el.querySelector("span")?.textContent ?? "");
}

beforeEach(() => {
  localStorage.removeItem("rra-menu-collapsed"); // 모두 지우면 "다른 탭에서 로그아웃한 창"이 되어 화면을 비운다 (ADR 0142)
  reloadMenuCollapse();
  onFeedback.mockClear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("기능이 생기면 메뉴가 보인다", () => {
  it("모든 자리가 차면 소유자 지시 순서 그대로 — 묶음 둘 + 공통 (axe 0)", async () => {
    setSession("c1", "staff", "직원");
    const { container } = renderFrame(FULL);
    expect(shown(mainNav())).toEqual([
      "연구작업실",
      "새 제안서",
      "내 과제",
      "제안서 검토",
      "문서 다듬기",
      "특허 문서",
      "연구정보실",
      "연구동향보고서",
      "성과 홍보문",
      "작성 가이드",
      "자료 현황",
      "오류·건의",
    ]);
    expect(within(mainNav()).getByRole("link", { name: "연구작업실" })).toHaveAttribute("href", "/");
    expect(within(mainNav()).getByRole("link", { name: "연구정보실" })).toHaveAttribute("href", "/trends");
    expect(within(mainNav()).getByRole("link", { name: /내 과제/ })).toHaveAttribute("href", "/projects");
    await expectNoA11yViolations(container);
  });

  it("기능이 없는 자리는 비고, 항목이 없는 묶음은 머리글도 없다", () => {
    setSession("c1", "staff", "직원");
    renderFrame(CORE);
    expect(shown(mainNav())).toEqual(["연구작업실", "새 제안서", "내 과제", "작성 가이드", "자료 현황"]);
    expect(screen.queryByText("연구정보실")).toBeNull();
  });

  it("사번 계정 전용 — 로그인 전과 공용 계정에는 없고 사번 계정·관리자에게 있다", () => {
    const has = () => within(mainNav()).queryByRole("link", { name: "제안서 검토" }) !== null;
    const first = renderFrame(FULL);
    expect(has()).toBe(false); // 로그인 전
    first.unmount();
    setSession("c3", "guest", "공용 계정");
    const guest = renderFrame(FULL);
    expect(has()).toBe(false);
    guest.unmount();
    setSession("c1", "staff", "직원");
    const staff = renderFrame(FULL);
    expect(has()).toBe(true);
    staff.unmount();
    setSession("c0", "admin", "관리자");
    renderFrame(FULL);
    expect(has()).toBe(true);
  });

  it("건수 훅은 로그인 뒤에만 불린다", async () => {
    const useCount = vi.fn(() => 7);
    const withCount: FeatureManifest[] = [{ id: "projects", menu: { slot: "projects", to: "/projects", label: "내 과제", useCount } }];
    const out = renderFrame(withCount);
    expect(useCount).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("7건")).toBeNull();
    out.unmount();
    setSession("c1", "staff", "직원");
    renderFrame(withCount);
    expect(within(mainNav()).getByRole("link", { name: /내 과제/ })).toContainElement(await screen.findByLabelText("7건"));
  });

  it("건수 훅은 서버 기능 스위치를 받은 뒤에 불린다 — 꺼진 기능의 API 를 응답 전에 부르지 않는다", async () => {
    setSession("c1", "staff", "직원");
    const useProjects = vi.fn(() => 7);
    const useRuns = vi.fn(() => 2);
    let release: (body: unknown) => void = () => undefined;
    const gate = new Promise<unknown>((resolve) => {
      release = resolve;
    });
    mockFetch({ "/healthz": () => gate });
    renderWithProviders(
      <RegistryProvider
        registry={buildRegistry([
          { id: "projects", menu: { slot: "projects", to: "/projects", label: "내 과제", useCount: useProjects } },
          { id: "proposal-list", menu: { slot: "projects", to: "/runs", label: "내 제안서", useCount: useRuns, fallback: true } },
        ])}
      >
        <Layout />
      </RegistryProvider>,
    );
    // 받는 중: 자리의 메뉴는 보이지만 건수(API)는 아직 없다
    expect(within(mainNav()).getByRole("link", { name: /내 과제/ })).toBeInTheDocument();
    expect(useProjects).not.toHaveBeenCalled();
    release({ status: "ok", features: { projects: false } });
    const mine = await within(mainNav()).findByRole("link", { name: /내 제안서/ });
    expect(mine).toContainElement(await screen.findByLabelText("2건"));
    expect(within(mainNav()).queryByRole("link", { name: /내 과제/ })).toBeNull();
    expect(useProjects).not.toHaveBeenCalled(); // 꺼진 기능의 건수는 한 번도 부르지 않았다
  });
});

describe("서버 기능 스위치", () => {
  it("/healthz features 가 false 인 기능의 메뉴를 숨긴다 — 하단 버전과 같은 조회 하나", async () => {
    setSession("c1", "staff", "직원");
    const { calls } = renderFrame(FULL, { health: { status: "ok", features: { trends: false, promo: false, refine: false, patents: true } } });
    await waitFor(() => expect(screen.queryByText("연구정보실")).toBeNull());
    expect(shown(mainNav())).toEqual(["연구작업실", "새 제안서", "내 과제", "제안서 검토", "특허 문서", "작성 가이드", "자료 현황", "오류·건의"]);
    expect(calls.filter((c) => c.url === "/healthz")).toHaveLength(1);
  });

  it("features 가 없는 서버(지금)면 전부 켜진 것으로 본다", async () => {
    setSession("c1", "staff", "직원");
    const { calls } = renderFrame(FULL);
    await waitFor(() => expect(calls.some((c) => c.url === "/healthz")).toBe(true));
    expect(within(mainNav()).getByRole("link", { name: "연구정보실" })).toBeInTheDocument();
  });
});

describe("묶음 접기·펴기", () => {
  it("단추로 접고 편다 — aria-expanded, 키보드, 새로 그려도(새로 고침) 유지", async () => {
    setSession("c1", "staff", "직원");
    const first = renderFrame(FULL);
    const nav = mainNav();
    const fold = within(nav).getByRole("button", { name: "연구작업실 메뉴 접기" });
    expect(fold).toHaveAttribute("aria-expanded", "true");
    const list = document.getElementById(fold.getAttribute("aria-controls")!)!;
    expect(list).toBeVisible();

    await userEvent.click(fold);
    const unfold = within(nav).getByRole("button", { name: "연구작업실 메뉴 펴기" });
    expect(unfold).toHaveAttribute("aria-expanded", "false");
    expect(list).not.toBeVisible();
    expect(within(nav).queryByRole("link", { name: "새 제안서" })).toBeNull();
    // 다른 묶음과 공통 메뉴, 머리글 이동은 그대로
    expect(within(nav).getByRole("link", { name: "연구동향보고서" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "연구작업실" })).toHaveAttribute("href", "/");
    expect(JSON.parse(localStorage.getItem("rra-menu-collapsed")!)).toEqual(["workspace"]);

    // 새로 고침 — 저장소에서 다시 읽는다
    first.unmount();
    reloadMenuCollapse();
    renderFrame(FULL);
    const again = within(mainNav()).getByRole("button", { name: "연구작업실 메뉴 펴기" });
    expect(again).toHaveAttribute("aria-expanded", "false");
    expect(within(mainNav()).queryByRole("link", { name: "새 제안서" })).toBeNull();

    // 키보드로 편다
    again.focus();
    await userEvent.keyboard("{Enter}");
    expect(within(mainNav()).getByRole("button", { name: "연구작업실 메뉴 접기" })).toHaveAttribute("aria-expanded", "true");
    expect(within(mainNav()).getByRole("link", { name: "새 제안서" })).toBeInTheDocument();
    expect(localStorage.getItem("rra-menu-collapsed")).toBeNull();
  });

  it("좁은 화면 접는 메뉴도 같은 구조이고 접힘 상태를 함께 쓴다", async () => {
    setSession("c1", "staff", "직원");
    const { container } = renderFrame(FULL);
    await userEvent.click(screen.getByRole("button", { name: "메뉴 열기" }));
    const menu = await screen.findByRole("dialog", { name: "메뉴" });
    const nav = within(menu).getByRole("navigation", { name: "주 메뉴(접는 메뉴)" });
    expect(shown(nav)).toEqual(shown(mainNav()));
    await expectNoA11yViolations(container);

    await userEvent.click(within(nav).getByRole("button", { name: "연구정보실 메뉴 접기" }));
    expect(within(nav).queryByRole("link", { name: "성과 홍보문" })).toBeNull();
    expect(within(mainNav()).getByRole("button", { name: "연구정보실 메뉴 펴기" })).toHaveAttribute("aria-expanded", "false");
    expect(menu).toHaveAttribute("open"); // 접기·펴기는 메뉴를 닫지 않는다

    // 머리글 글자를 누르면 이동하고 메뉴가 닫힌다
    await userEvent.click(within(nav).getByRole("link", { name: "연구정보실" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "메뉴 열기" })).toHaveAttribute("aria-expanded", "false"));
  });
});

describe("현재 위치 표시", () => {
  it("묶음 안 화면이면 항목과 머리글에, 머리글이 가리키는 화면이면 머리글에", () => {
    setSession("c1", "staff", "직원");
    const inside = renderFrame(FULL, { route: "/feasibility/d-1" });
    expect(within(mainNav()).getByRole("link", { name: "제안서 검토" })).toHaveAttribute("aria-current", "true");
    expect(within(mainNav()).getByRole("link", { name: "연구작업실" })).toHaveAttribute("aria-current", "true");
    expect(within(mainNav()).getByRole("link", { name: "연구정보실" })).not.toHaveAttribute("aria-current");
    expect(within(mainNav()).getByRole("link", { name: "새 제안서" })).not.toHaveAttribute("aria-current");
    inside.unmount();

    const exact = renderFrame(FULL, { route: "/trends" });
    expect(within(mainNav()).getByRole("link", { name: "연구정보실" })).toHaveAttribute("aria-current", "page");
    expect(within(mainNav()).getByRole("link", { name: "연구동향보고서" })).toHaveAttribute("aria-current", "page");
    expect(within(mainNav()).getByRole("link", { name: "연구작업실" })).not.toHaveAttribute("aria-current");
    exact.unmount();

    renderFrame(FULL, { route: "/sources" });
    expect(within(mainNav()).getByRole("link", { name: "자료 현황" })).toHaveAttribute("aria-current", "page");
    expect(within(mainNav()).getByRole("link", { name: "연구작업실" })).not.toHaveAttribute("aria-current");
  });
});

describe("동작 항목·떠 있는 버튼·위쪽 막대 항목", () => {
  it("오류·건의 자리는 주소 이동이 아니라 동작 — 누르면 기능의 onSelect 가 불린다", async () => {
    renderFrame(FULL);
    const item = within(mainNav()).getByRole("button", { name: "오류·건의" });
    await userEvent.click(item);
    expect(onFeedback).toHaveBeenCalledOnce();
    expect(onFeedback.mock.calls[0]![0].requireLogin).toBeTypeOf("function");
  });

  it("기능이 등록한 떠 있는 버튼과 위쪽 막대 항목을 화면 틀이 그린다 — 서버가 끄면 사라진다", async () => {
    const Floating = () => <button type="button">오류·건의 보내기</button>;
    const Bell = () => <button type="button">알림</button>;
    const extra: FeatureManifest[] = [...CORE, { id: "feedback", globalButtons: [Floating] }, { id: "notifications", topBarItems: [Bell] }];
    const on = renderFrame(extra);
    expect(screen.getByRole("button", { name: "오류·건의 보내기" })).toBeInTheDocument();
    expect(within(screen.getByRole("banner")).getByRole("button", { name: "알림" })).toBeInTheDocument();
    on.unmount();
    renderFrame(extra, { health: { status: "ok", features: { feedback: false } } });
    await waitFor(() => expect(screen.queryByRole("button", { name: "오류·건의 보내기" })).toBeNull());
    expect(screen.getByRole("button", { name: "알림" })).toBeInTheDocument();
  });
});
