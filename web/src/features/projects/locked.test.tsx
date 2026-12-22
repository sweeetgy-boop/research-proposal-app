/** 잠긴 문서 (ADR 0108) — 과제 폴더의 문서 줄·내 과제의 "잠긴 문서"·기능 화면의 안내.
 *  더 새 버전에서 만든 문서는 제목·종류 이름·"잠김"으로만 보이고 [열기] 대신 [지우기]가 있다.
 *  자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { ProjectRef } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { ApiError } from "@/api/client";
import { clearSession, setSession } from "@/auth/session";
import { ProblemBanner } from "@/components/ProblemBanner";
import { LOCKED_NOTE, lockedDetail } from "@/lib/lockedDoc";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "./feature";
import { feature as runsFeature } from "@/features/runs/feature";
import { isLocked, type FolderDoc } from "./model";

const STAGES = [{ key: "proposal", label: "제안" }];
const NOTE = LOCKED_NOTE;
const LOCKED_PROMO: FolderDoc = {
  doc_id: "d-cccccccccccc",
  kind: "promo",
  kind_label: "연구과제 홍보문",
  title: "연구과제 홍보문(시작) — 지어낸 배수 연구",
  status: "draft",
  status_label: "작성 중",
  source: "doc",
  updated_at: "2026-12-22T01:00:00+00:00",
  locked: true,
  lock_message: NOTE,
};
const LOCKED_UNKNOWN: FolderDoc = { doc_id: "d-dddddddddddd", kind: "hologram_brief", kind_label: "알 수 없는 문서", title: "나중 버전의 문서", source: "doc", locked: true };
const OPEN_PLAN: FolderDoc = { doc_id: "d-aaaaaaaaaaaa", kind: "research_plan", kind_label: "연구계획서", title: "지어낸 연구계획서", status: "draft", status_label: "작성 중", source: "doc", locked: false };
const PROJECT: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "지어낸 배수 연구",
  stage: "proposal",
  stage_label: "제안",
  stage_steps: [{ key: "proposal", label: "제안", state: "current" }],
  doc_count: 3,
  documents: [OPEN_PLAN, LOCKED_PROMO, LOCKED_UNKNOWN],
  deadlines: [],
  next_deadline: null,
};
const PLANS = { id: "plans", docKinds: [{ kind: "research_plan", label: "연구계획서", open: (d: { doc_id: string }) => `/plans/${d.doc_id}` }] };
const PROMO = { id: "promo", docKinds: [{ kind: "promo", label: "연구과제 홍보문", open: (d: { doc_id: string }) => `/promo/${d.doc_id}` }] };
const REG = buildRegistry([projectsFeature, runsFeature, PLANS, PROMO]);

function lockedProblem(): Response {
  return new Response(JSON.stringify({ type: "about:blank", title: "상태 충돌", status: 409, detail: NOTE, code: "doc_locked", doc: { id: LOCKED_PROMO.doc_id, locked: true } }), {
    status: 409,
    headers: { "content-type": "application/problem+json" },
  });
}

function open(route: string, routes: Parameters<typeof mockFetch>[0] = {}) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features: { projects: true } },
    "/v1/projects": { projects: [PROJECT], stages: STAGES, locked_docs: [] },
    [`/v1/projects/${PROJECT.id}`]: { project: PROJECT, stages: STAGES },
    ...routes,
  });
  const view = renderWithProviders(
    <RegistryProvider registry={REG}>
      <Routes>
        {featureRoutes(REG.routes)}
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>
    </RegistryProvider>,
    { route },
  );
  return { ...fetched, ...view };
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("잠긴 문서", () => {
  it("잠김 판정 — locked 가 true 일 때만", () => {
    expect(isLocked(LOCKED_PROMO)).toBe(true);
    expect(isLocked(OPEN_PLAN)).toBe(false);
    expect(isLocked({})).toBe(false);
    expect(lockedDetail(new ApiError({ type: "about:blank", title: "", status: 409, detail: "안내", code: "doc_locked" }))).toBe("안내");
    expect(lockedDetail(new ApiError({ type: "about:blank", title: "", status: 409, detail: "", code: "doc_locked" }))).toBe(NOTE);
    expect(lockedDetail(new ApiError({ type: "about:blank", title: "", status: 409, detail: "다른 충돌" }))).toBeNull();
    expect(lockedDetail(new Error("연결"))).toBeNull();
  });

  it("과제 폴더 — 잠긴 줄은 종류 이름·잠김·안내만, 열기 없음, 이웃 문서는 그대로", async () => {
    const { container } = open(`/projects/${PROJECT.id}`);
    const docs = within(await screen.findByRole("list", { name: "문서 목록" })).getAllByRole("listitem");
    expect(docs).toHaveLength(3);
    expect(within(docs[0]!).getByRole("link", { name: /연구계획서 열기/ })).toHaveAttribute("href", "/plans/d-aaaaaaaaaaaa");
    expect(docs[0]).not.toHaveAttribute("data-locked");
    // 아는 종류의 잠긴 문서 — 그 기능이 켜져 있어도 열기 단추가 없다
    expect(docs[1]).toHaveAttribute("data-locked", "true");
    expect(within(docs[1]!).getByText("연구과제 홍보문")).toBeInTheDocument();
    expect(within(docs[1]!).getByText("잠김")).toBeInTheDocument();
    expect(within(docs[1]!).getByText(NOTE)).toBeInTheDocument();
    expect(within(docs[1]!).getByText(/지어낸 배수 연구/)).toBeInTheDocument();
    expect(within(docs[1]!).queryByRole("link")).toBeNull();
    expect(within(docs[1]!).queryByText("작성 중")).toBeNull(); // 상태 칩 대신 잠김
    // 모르는 종류 — 서버가 준 "알 수 없는 문서", 안내는 화면의 같은 문구
    expect(within(docs[2]!).getByText("알 수 없는 문서")).toBeInTheDocument();
    expect(within(docs[2]!).getByText("잠김")).toBeInTheDocument();
    expect(within(docs[2]!).getByText(NOTE)).toBeInTheDocument();
    expect(within(docs[2]!).queryByRole("link")).toBeNull();
    expect(container.textContent).not.toMatch(/d-cccccccccccc|d-dddddddddddd|hologram|doc_locked|needs|\brun\b/i);
    await expectNoA11yViolations(container);
  });

  it("잠긴 문서 지우기 — 한 번 더 묻고 DELETE, 실패하면 안내", async () => {
    const user = userEvent.setup();
    let gone = false;
    const { calls } = open(`/projects/${PROJECT.id}`, {
      [`/v1/docs/${LOCKED_PROMO.doc_id}`]: () => {
        gone = true;
        return new Response(null, { status: 204 });
      },
      [`/v1/docs/${LOCKED_UNKNOWN.doc_id}`]: () => problem(404, "문서를 찾을 수 없습니다."),
      [`/v1/projects/${PROJECT.id}`]: () => ({ project: { ...PROJECT, documents: gone ? [OPEN_PLAN, LOCKED_UNKNOWN] : PROJECT.documents }, stages: STAGES }),
    });
    const row = (await screen.findAllByRole("listitem")).find((li) => li.getAttribute("data-locked") === "true")!;
    await user.click(within(row).getByRole("button", { name: /잠긴 문서 지우기/ }));
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(false); // 아직 묻는 중
    const confirm = within(row).getByRole("group", { name: "잠긴 문서 지우기 확인" });
    await user.click(within(confirm).getByRole("button", { name: "취소" }));
    expect(within(row).queryByRole("group", { name: "잠긴 문서 지우기 확인" })).toBeNull();
    await user.click(within(row).getByRole("button", { name: /잠긴 문서 지우기/ }));
    await user.click(within(within(row).getByRole("group", { name: "잠긴 문서 지우기 확인" })).getByRole("button", { name: "지우기" }));
    await waitFor(() => expect(calls.some((c) => c.url === `/v1/docs/${LOCKED_PROMO.doc_id}` && c.init?.method === "DELETE")).toBe(true));
    await waitFor(() => expect(within(screen.getByRole("list", { name: "문서 목록" })).getAllByRole("listitem")).toHaveLength(2));
    // 지우기가 실패하면 그 줄에 안내
    const other = within(screen.getByRole("list", { name: "문서 목록" })).getAllByRole("listitem")[1]!;
    await user.click(within(other).getByRole("button", { name: /잠긴 문서 지우기/ }));
    await user.click(within(within(other).getByRole("group", { name: "잠긴 문서 지우기 확인" })).getByRole("button", { name: "지우기" }));
    expect(await within(other).findByText("문서를 찾을 수 없습니다.")).toBeInTheDocument();
  });

  it("내 과제 — 과제에 달리지 않은 잠긴 문서도 보인다, 없으면 구획 없음", async () => {
    const first = open("/projects");
    await screen.findByRole("list", { name: "과제 목록" });
    expect(screen.queryByText(/잠긴 문서/)).toBeNull();
    first.unmount();
    vi.unstubAllGlobals();
    const stray: FolderDoc = { ...LOCKED_PROMO, doc_id: "d-eeeeeeeeeeee", title: "과제 없는 잠긴 홍보문" };
    const { container } = open("/projects", { "/v1/projects": { projects: [PROJECT], stages: STAGES, locked_docs: [stray] } });
    const list = await screen.findByRole("list", { name: "잠긴 문서 목록" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(1);
    expect(within(rows[0]!).getByText("과제 없는 잠긴 홍보문")).toBeInTheDocument();
    expect(within(rows[0]!).getByText("잠김")).toBeInTheDocument();
    expect(within(rows[0]!).getByRole("button", { name: /잠긴 문서 지우기/ })).toBeInTheDocument();
    expect(within(rows[0]!).queryByRole("link")).toBeNull();
    expect(screen.getByRole("heading", { name: /잠긴 문서 1건/ })).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("기능 화면이 잠긴 문서를 열면 — 일반 오류가 아니라 잠김 안내, 다시 시도 없음", async () => {
    const res = lockedProblem();
    const body = (await res.json()) as { detail: string; code: string; status: number };
    const error = new ApiError({ type: "about:blank", title: "상태 충돌", status: body.status, detail: body.detail, code: body.code });
    const { container } = renderWithProviders(<ProblemBanner error={error} onRetry={() => undefined} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveAttribute("data-locked", "true");
    expect(within(alert).getByText("잠긴 문서입니다")).toBeInTheDocument();
    expect(within(alert).getByText(NOTE)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "다시 시도" })).toBeNull();
    expect(container.textContent).not.toMatch(/지금은 진행할 수 없습니다|409|상태 충돌|doc_locked/);
    await expectNoA11yViolations(container);
  });

  it("꺼진 기능 때문에 잠긴 문서 — 서버가 준 문구 그대로(더 새 버전 문구가 아니다)", async () => {
    const OFF = "이 문서를 다루는 기능이 꺼져 있어 지금은 열 수 없습니다. 관리자에게 알려 주십시오.";
    const off: FolderDoc = { ...LOCKED_PROMO, lock_message: OFF };
    open(`/projects/${PROJECT.id}`, { [`/v1/projects/${PROJECT.id}`]: { project: { ...PROJECT, documents: [off] }, stages: STAGES } });
    const row = (await screen.findAllByRole("listitem")).find((li) => li.getAttribute("data-locked") === "true")!;
    expect(within(row).getByText(OFF)).toBeInTheDocument();
    expect(within(row).getByText("잠김")).toBeInTheDocument();
    expect(within(row).queryByText(NOTE)).toBeNull();
    expect(within(row).queryByRole("link")).toBeNull();
    // 기능 화면·공용 화면의 안내도 서버 문구
    const error = new ApiError({ type: "about:blank", title: "", status: 409, detail: OFF, code: "doc_locked" });
    const banner = renderWithProviders(<ProblemBanner error={error} />);
    const alert = within(banner.container).getByRole("alert");
    expect(alert).toHaveAttribute("data-locked", "true");
    expect(within(alert).getByText(OFF)).toBeInTheDocument();
    expect(within(alert).queryByText(NOTE)).toBeNull();
  });

  it("다른 409 는 종전 그대로 오류로 보인다", () => {
    const error = new ApiError({ type: "about:blank", title: "", status: 409, detail: "다른 창에서 먼저 저장했습니다." });
    renderWithProviders(<ProblemBanner error={error} onRetry={() => undefined} />);
    expect(screen.getByRole("alert")).not.toHaveAttribute("data-locked");
    expect(screen.getByText("지금은 진행할 수 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeInTheDocument();
  });
});
