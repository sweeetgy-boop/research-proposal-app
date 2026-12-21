/** 오류·건의 (ADR 0098) — 화면 이름, 단추 자리 계산, 대화상자 접수, 로그인 전 안내, 관리자 탭. 글은 모두 지어낸 것이다. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, componentsOn, registry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { LoginDialogProvider } from "@/features/auth/LoginDialog";
import { feature as adminFeature } from "@/features/admin/feature";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { FeedbackList, FeedbackRow } from "./api";
import { BASE_GAP, BAR_GAP, clearBottom, REST_RANGE, restBottom } from "./clearance";
import { feature } from "./feature";
import FeedbackButton from "./FeedbackButton";
import { DONE_TEXT, PRIVACY_NOTE } from "./FeedbackDialog";
import { openFeedback } from "./openBus";
import { pathForReport, screenNameFor } from "./screenName";

const RUN = "/runs/20261219103000-ab12cd34/draft";

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("지금 화면 이름 — 경로 표시에서, 제목·번호 없이", () => {
  it.each([
    ["/", "연구작업실"],
    ["/new", "새 제안서 › ① 아이디어 입력"],
    [RUN, "내 과제 › ③ 초안 보기"],
    ["/runs/20261219103000-ab12cd34", "내 과제 › ③ 진행"],
    ["/projects/p-0123456789ab", "내 과제 › 과제 폴더"],
    ["/admin", "관리자 화면"],
    ["/guide", "작성 가이드"],
  ])("%s → %s", (path, name) => {
    const got = screenNameFor(path, registry);
    expect(got).toBe(name);
    expect(got).not.toMatch(/제목 미정|20261219|p-0123|Research Studio/);
  });

  it("보내는 경로에는 물음표·# 뒤가 없다", () => {
    expect(pathForReport(`${RUN}?tab=x#y`)).toBe(RUN);
    expect(pathForReport("")).toBe("/");
  });
});

describe("단추 자리 — 아래에 붙은 막대 위로", () => {
  const bar = document.createElement("div");
  const plain = document.createElement("div");
  beforeAll(() => {
    bar.style.position = "fixed";
    document.body.append(bar, plain);
  });

  it("막대가 없으면 기본 자리, 있으면 그 위로 올라간다", () => {
    const height = window.innerHeight;
    expect(clearBottom(null, 10, () => [plain])).toBe(BASE_GAP);
    // 아래 100px 을 고정 막대가 덮는다
    const probe = (_x: number, y: number) => (y > height - 100 ? [bar, plain] : [plain]);
    const got = clearBottom(null, 10, probe);
    expect(got).toBeGreaterThanOrEqual(100 + BAR_GAP);
    expect(got).toBeLessThan(100 + BAR_GAP + 8);
  });

  it("막대와 그 위 쪽지 사이의 좁은 틈에는 들어가지 않는다", () => {
    const height = window.innerHeight;
    // 아래 0~60px 막대, 76~120px 쪽지(사이 16px 틈) → 쪽지 위로
    const probe = (_x: number, y: number) => (y > height - 60 || (y < height - 76 && y > height - 120) ? [bar] : [plain]);
    expect(clearBottom(null, 10, probe)).toBeGreaterThanOrEqual(120 + BAR_GAP);
    // 아래는 비고 쪽지만 떠 있어도 그 위로
    expect(clearBottom(null, 10, (_x, y) => (y < height - 16 && y > height - 60 ? [bar] : [plain]))).toBeGreaterThanOrEqual(60 + BAR_GAP);
  });

  it("sticky 막대(④ 저장 막대처럼 화면 아래에 붙은 것)도 피한다 — 실제 계산된 position 으로 본다", () => {
    const sticky = document.createElement("div");
    sticky.style.position = "sticky";
    const relative = document.createElement("div");
    relative.style.position = "relative";
    document.body.append(sticky, relative);
    const height = window.innerHeight;
    expect(clearBottom(null, 10, (_x, y) => (y > height - 90 ? [sticky, relative] : [relative]))).toBeGreaterThanOrEqual(90 + BAR_GAP);
    expect(clearBottom(null, 10, () => [relative])).toBe(BASE_GAP); // relative·static 은 덮개가 아니다
  });

  it("고정된 틀 안의 것(알림 쪽지 등)도 덮개로 본다", () => {
    const child = document.createElement("span");
    bar.append(child);
    const height = window.innerHeight;
    expect(clearBottom(null, 10, (_x, y) => (y > height - 40 ? [child] : [plain]))).toBeGreaterThanOrEqual(40 + BAR_GAP);
  });

  it("단추 자신과 화면 전체를 덮는 것은 피할 대상이 아니다", () => {
    const own = document.createElement("button");
    own.style.position = "fixed";
    expect(clearBottom(own, 10, () => [own])).toBe(BASE_GAP);
    expect(clearBottom(null, 10, () => [bar])).toBe(BASE_GAP);
    expect(
      clearBottom(null, 10, () => {
        throw new Error("짚을 수 없음");
      }),
    ).toBe(BASE_GAP);
  });
});

describe("단추 자리 — 멈춘 뒤에는 가까운 범위에서 본문 조작 요소도 피한다 (좁은 화면 360px)", () => {
  const bar = document.createElement("div");
  const plain = document.createElement("div");
  const area = document.createElement("textarea");
  const link = document.createElement("a");
  beforeAll(() => {
    bar.style.position = "fixed";
    link.href = "/x";
    document.body.append(bar, plain, area, link);
  });
  const COLS = [310, 328, 346]; // 단추의 왼쪽·가운데·오른쪽 세로줄

  it("글 칸(크기 조절 모서리)이 단추 자리에 있으면 그 위의 빈자리로 — 기본 자리에서 REST_RANGE 안", () => {
    const height = window.innerHeight;
    // 아래 60px 막대, 그 위 60~160px 글 칸
    const probe = (_x: number, y: number) => (y > height - 60 ? [bar] : y > height - 160 ? [area, plain] : [plain]);
    const base = clearBottom(null, 328, probe); // 막대만 볼 때(스크롤하는 동안·기본 자리)
    expect(base).toBeLessThan(160);
    const rest = restBottom(null, 328, COLS, probe);
    expect(rest).toBeGreaterThanOrEqual(160 + BAR_GAP);
    expect(rest - base).toBeLessThanOrEqual(REST_RANGE);
  });

  it("가운데가 아니라 단추 가장자리만 걸치는 조작 요소도 본다", () => {
    const height = window.innerHeight;
    const probe = (x: number, y: number) => (x <= 312 && y > height - 100 ? [link] : [plain]);
    expect(restBottom(null, 328, COLS, probe)).toBeGreaterThanOrEqual(100 + BAR_GAP);
    expect(restBottom(null, 328, [328], probe)).toBe(BASE_GAP);
  });

  it("한정 범위 안에 빈자리가 없으면 기본 자리 그대로 — 숨기거나 멀리 옮기지 않는다", () => {
    const height = window.innerHeight;
    // 막대 위 300px 가 글 칸으로 차 있다(그 위에는 빈자리가 있어도 범위 밖)
    const probe = (_x: number, y: number) => (y > height - 60 ? [bar] : y > height - 360 ? [area] : [plain]);
    expect(restBottom(null, 328, COLS, probe)).toBe(clearBottom(null, 328, probe));
    // 전부 글 칸이어도 기본 자리
    const full = (_x: number, y: number) => (y > height - 60 ? [bar] : [area]);
    expect(restBottom(null, 328, COLS, full)).toBe(clearBottom(null, 328, full));
  });

  it("조작 요소가 없으면 기본 자리, 단추 자신은 조작 요소로 보지 않는다", () => {
    const height = window.innerHeight;
    const probe = (_x: number, y: number) => (y > height - 60 ? [bar] : [plain]);
    expect(restBottom(null, 328, COLS, probe)).toBe(clearBottom(null, 328, probe));
    const own = document.createElement("button");
    own.style.position = "fixed";
    expect(restBottom(own, 328, COLS, () => [own])).toBe(BASE_GAP);
  });
});

function Frame() {
  return (
    <LoginDialogProvider>
      <p>화면 본문</p>
      <FeedbackButton />
    </LoginDialogProvider>
  );
}

describe("[오류·건의] 단추와 대화상자", () => {
  it("열면 지금 화면 이름·안내가 보이고, 보내면 접수했습니다 — 보낸 값에 제목·번호가 없다 (axe 0)", async () => {
    let body: Record<string, string> | null = null;
    const { calls } = mockFetch({
      "/healthz": { status: "ok" },
      "/v1/feedback": (init?: RequestInit) => {
        body = JSON.parse(String(init?.body));
        return { id: "f-0123456789abcdef" };
      },
    });
    const { container } = renderWithProviders(<Frame />, { route: `${RUN}?q=1` });
    const button = screen.getByRole("button", { name: "오류·건의" });
    await userEvent.click(button);
    const dialog = await screen.findByRole("dialog", { name: "오류·건의 보내기" });
    expect(within(dialog).getByTestId("feedback-screen")).toHaveTextContent("내 과제 › ③ 초안 보기");
    expect(within(dialog).getByText(PRIVACY_NOTE)).toBeInTheDocument();
    const send = within(dialog).getByRole("button", { name: "보내기" });
    expect(send).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("radio", { name: /건의/ }));
    const typed = "표 머리글이 겹쳐 보입니다";
    await userEvent.type(within(dialog).getByLabelText("내용"), typed);
    expect(calls.filter((c) => c.url === "/v1/feedback")).toEqual([]); // 치는 동안은 보내지 않는다
    expect(within(dialog).getByText(`${typed.length} / 2,000자`)).toBeInTheDocument();
    await expectNoA11yViolations(container);
    await userEvent.click(send);
    expect(await within(dialog).findByTestId("feedback-done")).toHaveTextContent(DONE_TEXT);
    expect(body).toEqual({ kind: "idea", text: "표 머리글이 겹쳐 보입니다", path: RUN, screen: "내 과제 › ③ 초안 보기" });
    expect(JSON.stringify(body)).not.toContain("제목 미정");
    await userEvent.click(within(dialog).getByRole("button", { name: "확인" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // 다시 열면 빈 글로 새로 쓴다
    await userEvent.click(button);
    expect(await screen.findByLabelText("내용")).toHaveValue("");
  });

  it("서버가 거절하면 그 까닭을 보이고 글은 남는다", async () => {
    mockFetch({ "/healthz": { status: "ok" }, "/v1/feedback": () => problem(429, "방금 보낸 것이 접수됐습니다. 잠시 뒤에 다시 보내 주십시오.") });
    renderWithProviders(<Frame />, { route: "/" });
    await userEvent.click(screen.getByRole("button", { name: "오류·건의" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.type(within(dialog).getByLabelText("내용"), "두 번째");
    await userEvent.click(within(dialog).getByRole("button", { name: "보내기" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("잠시 뒤에 다시 보내 주십시오");
    expect(within(dialog).getByLabelText("내용")).toHaveValue("두 번째");
  });

  it("[취소] 로 닫는다 — 보내기 전의 글은 다시 열어도 남는다(Esc 는 e2e 가 본다)", async () => {
    mockFetch({ "/healthz": { status: "ok" } });
    renderWithProviders(<Frame />, { route: "/" });
    await userEvent.click(screen.getByRole("button", { name: "오류·건의" }));
    await userEvent.type(await screen.findByLabelText("내용"), "쓰다 만 글");
    await userEvent.click(screen.getByRole("button", { name: "취소" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(screen.getByRole("button", { name: "오류·건의" }));
    expect(await screen.findByLabelText("내용")).toHaveValue("쓰다 만 글");
  });

  it("로그인 전에 누르면 로그인 창을 띄우고 아무것도 보내지 않는다", async () => {
    clearSession();
    const { calls } = mockFetch({ "/healthz": { status: "ok" } });
    renderWithProviders(<Frame />, { route: "/" });
    await userEvent.click(screen.getByRole("button", { name: "오류·건의" }));
    expect(await screen.findByRole("dialog", { name: "로그인" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "오류·건의 보내기" })).toBeNull();
    expect(calls.filter((c) => c.url.startsWith("/v1/feedback"))).toEqual([]);
  });

  it("메뉴의 '오류·건의'(openFeedback)도 같은 대화상자를 연다", async () => {
    mockFetch({ "/healthz": { status: "ok" } });
    renderWithProviders(<Frame />, { route: "/new" });
    act(() => openFeedback());
    const dialog = await screen.findByRole("dialog", { name: "오류·건의 보내기" });
    expect(within(dialog).getByTestId("feedback-screen")).toHaveTextContent("새 제안서 › ① 아이디어 입력");
  });
});

describe("등록", () => {
  it("메뉴 자리 feedback·떠 있는 단추·관리자 탭(order 10) — 서버가 끄면 모두 숨는다", () => {
    const reg = buildRegistry([feature, adminFeature]);
    expect(reg.menu.feedback?.entry.label).toBe("오류·건의");
    expect(componentsOn(reg.globalButtons).map((b) => b.featureId)).toEqual(["feedback"]);
    expect(componentsOn(reg.globalButtons, { feedback: false })).toEqual([]);
    expect(reg.adminTabs.map((t) => t.label)).toEqual(["알림·설정", "오류·건의"]);
  });
});

const row = (over: Partial<FeedbackRow>): FeedbackRow => ({
  id: "f-0123456789abcdef",
  kind: "bug",
  kind_label: "오류",
  text: "저장 단추가 눌리지 않습니다.\n두 번째 줄",
  screen: "내 과제 › ③ 초안 보기",
  path: "/runs/:id/draft",
  account_kind: "staff",
  account_label: "직원",
  created_at: new Date(Date.now() - 5 * 60_000).toISOString(),
  app_version: "abc1234",
  status: "new",
  status_label: "새 접수",
  ...over,
});
const LIST: FeedbackList = {
  items: [row({}), row({ id: "f-fedcba9876543210", kind: "idea", kind_label: "건의", account_kind: "guest", account_label: "공용 계정", status: "done", status_label: "처리함", text: "<b>굵게</b> 해 주세요" })],
  counts: { new: 1, seen: 0, done: 1, total: 2 },
};

describe("관리자 탭 '오류·건의'", () => {
  beforeEach(() => setSession("c1", "admin", "관리자"));

  function openAdmin(routes: Record<string, unknown> = {}) {
    const reg = buildRegistry([adminFeature, feature]);
    const fetched = mockFetch({
      "/healthz": { status: "ok" },
      "/v1/admin/overview": { mail: { ready: true, admin_ready: true, missing: [] }, notifications: { enabled: true, items: [], unread: 0, total: 0 }, mail_failures: { count: 0, recent: [] }, daily_jobs: [] },
      "/v1/admin/feedback": LIST,
      ...routes,
    });
    return {
      ...fetched,
      ...renderWithProviders(
        <RegistryProvider registry={reg}>
          <Routes>
            {featureRoutes(reg.routes)}
            <Route path="*" element={<p>다른 화면</p>} />
          </Routes>
        </RegistryProvider>,
        { route: "/admin?tab=feedback" },
      ),
    };
  }

  it("목록 — 종류·상태·화면 이름·가린 경로·계정 종류·앱 버전, 글은 글자 그대로 (axe 0)", async () => {
    const { container } = openAdmin();
    const rows = await screen.findAllByTestId("feedback-row");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("오류");
    expect(rows[0]).toHaveTextContent("새 접수");
    expect(rows[0]).toHaveTextContent("내 과제 › ③ 초안 보기");
    expect(rows[0]).toHaveTextContent("/runs/:id/draft");
    expect(rows[0]).toHaveTextContent("직원");
    expect(rows[0]).toHaveTextContent("abc1234");
    expect(rows[1]).toHaveTextContent("<b>굵게</b> 해 주세요");
    expect(rows[1]!.querySelector("b")).toBeNull();
    expect(screen.getByRole("heading", { name: /오류·건의/ })).toHaveTextContent("새 접수 1건");
    expect(within(rows[1]!).queryByRole("button", { name: /처리함으로/ })).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("상태 바꾸기·거르기", async () => {
    const { calls } = openAdmin({ "/v1/admin/feedback/f-0123456789abcdef/status": row({ status: "seen", status_label: "확인함" }) });
    const [first] = await screen.findAllByTestId("feedback-row");
    await userEvent.click(within(first!).getByRole("button", { name: /확인함으로/ }));
    await waitFor(() => {
      const call = calls.find((c) => c.url === "/v1/admin/feedback/f-0123456789abcdef/status");
      expect(JSON.parse(String(call?.init?.body))).toEqual({ status: "seen" });
    });
    const filter = within(screen.getByRole("group", { name: "접수 상태로 거르기" }));
    await userEvent.click(filter.getByRole("button", { name: /^처리함/ }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/admin/feedback?status=done")).toBe(true));
    expect(filter.getByRole("button", { name: /^처리함/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("비어 있으면 그렇게 알린다", async () => {
    openAdmin({ "/v1/admin/feedback": { items: [], counts: { new: 0, seen: 0, done: 0, total: 0 } } });
    expect(await screen.findByText("접수된 오류·건의가 없습니다.")).toBeInTheDocument();
  });
});
