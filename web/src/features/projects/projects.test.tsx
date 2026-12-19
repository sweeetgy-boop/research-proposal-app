/** 내 과제·과제 폴더 (ADR 0092) — 목록, 폴더(단계·날짜·기한·문서), 기능이 등록한 동작 버튼·패널,
 *  모르는 문서 종류, `/runs` 넘기기. 자료는 모두 지어낸 것이다. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { FeatureManifest, ProjectRef } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, registry as appRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "./feature";
import { feature as runsFeature } from "@/features/runs/feature";
import { daysLeftText, docStatusView, formatDay, hasKind, nextDeadlineText, projectTitle, stagePercent } from "./model";
import { stageTone } from "./model";

const STAGES = [
  { key: "proposal", label: "제안" },
  { key: "review", label: "검토" },
  { key: "plan", label: "계획" },
  { key: "running", label: "수행" },
  { key: "done", label: "완료" },
];
const steps = (at: number) =>
  STAGES.map((s, i) => ({ ...s, state: (i < at ? "done" : i === at ? "current" : "todo") as "done" | "current" | "todo" }));
const DUE = { key: "due_on", label: "완료예정일", date: "2027-03-01", basis: "", days_left: 72 };
const KICKOFF = { key: "kickoff", label: "착수 보고", date: "2027-01-20", basis: "세칙 제27조", days_left: 32 };
const PAST = { key: "plan_due", label: "계획서 제출", date: "2026-12-01", basis: "", days_left: -18 };
const RUN_ID = "20261201090000-abcd1234";

const ALPHA: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "선로 배수 개선 연구",
  started_on: null,
  due_on: "2027-03-01",
  stage: "plan",
  stage_label: "계획",
  stage_steps: steps(2),
  doc_count: 3,
  documents: [
    { doc_id: RUN_ID, kind: "proposal", kind_label: "제안서", title: "선로 배수 개선 연구", status: "drafted", status_label: "", source: "run", updated_at: "2026-12-18T01:00:00+00:00" },
    { doc_id: "d-aaaaaaaaaaaa", kind: "research_plan", kind_label: "연구계획서", title: "배수 개선 연구계획서", status: "done", status_label: "완료", source: "doc", updated_at: "2026-12-19T01:00:00+00:00" },
    { doc_id: "d-bbbbbbbbbbbb", kind: "some_future_kind", kind_label: "문서", title: "나중에 생길 문서", status: "draft", status_label: "작성 중", source: "doc", updated_at: "2026-12-19T02:00:00+00:00" },
  ],
  deadlines: [PAST, KICKOFF, DUE],
  next_deadline: KICKOFF,
  updated_at: "2026-12-19T02:00:00+00:00",
  origin: "auto",
};
const BETA: ProjectRef = {
  id: "p-bbbbbbbbbbbb",
  title: "",
  stage: "proposal",
  stage_label: "제안",
  stage_steps: steps(0),
  doc_count: 0,
  documents: [],
  deadlines: [],
  next_deadline: null,
  updated_at: "2026-12-10T02:00:00+00:00",
  origin: "user",
};

const Outcomes = ({ project }: { project: ProjectRef }) => <p>예상 성과 패널 — 문서 {project.documents?.length ?? 0}건</p>;
const Shares = () => <p>공유 패널</p>;
const EXTRA: FeatureManifest[] = [
  {
    id: "plans",
    docKinds: [{ kind: "research_plan", label: "연구계획서(세칙 별지 3)", open: (d) => `/plans/${d.doc_id}` }],
    projectActions: [
      { id: "plan-new", label: "연구계획서 만들기", to: (p) => `/plans/new?project=${p.id}`, order: 20, when: (p) => (p.documents ?? []).some((d) => d.kind === "proposal") },
    ],
  },
  { id: "feasibility", projectActions: [{ id: "review-new", label: "타당성 검토서 만들기", to: (p) => `/feasibility/new?project=${p.id}`, order: 10, staffOnly: true }] },
  { id: "outcomes", projectPanels: [{ id: "outcomes", element: Outcomes, order: 20 }] },
  { id: "shares", projectPanels: [{ id: "shares", lazy: () => Promise.resolve({ default: Shares }), order: 10, staffOnly: true }] },
];
const REG = buildRegistry([projectsFeature, runsFeature, ...EXTRA]);

function App({ registry = REG }: { registry?: typeof REG }) {
  return (
    <RegistryProvider registry={registry}>
      <Routes>
        {featureRoutes(registry.routes)}
        <Route path="/new" element={<p>새 제안서 화면</p>} />
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>
    </RegistryProvider>
  );
}

type Routes_ = Parameters<typeof mockFetch>[0];
function open(route: string, routes: Routes_ = {}, health: object = { status: "ok", features: { projects: true } }) {
  const fetched = mockFetch({
    "/healthz": health,
    "/v1/projects": { projects: [ALPHA, BETA], stages: STAGES },
    [`/v1/projects/${ALPHA.id}`]: { project: ALPHA, stages: STAGES },
    [`/v1/projects/${BETA.id}`]: { project: BETA, stages: STAGES },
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
  it("기한 글자·날짜 표시", () => {
    expect(formatDay("2027-03-01")).toBe("2027. 3. 1.");
    expect(formatDay("내일")).toBe("내일");
    expect(formatDay(null)).toBe("");
    expect([72, 0, -3].map((n) => daysLeftText({ days_left: n }))).toEqual(["D-72", "오늘", "3일 지남"]);
    expect(daysLeftText({})).toBe("");
    expect(nextDeadlineText({ next_deadline: DUE })).toBe("완료예정일 2027. 3. 1. (D-72)");
    expect(nextDeadlineText({ next_deadline: null })).toBeNull();
    expect(projectTitle({ title: "  " })).toBe("제목 미정");
  });

  it("문서 상태 칩 — 제안서는 제안서 목록과 같은 표, 작업 문서는 서버가 준 이름", () => {
    expect(docStatusView({ status: "drafted", source: "run" })).toEqual({ tone: "writing", label: "작성 중" });
    expect(docStatusView({ status: "final_reviewing", source: "run" })).toEqual({ tone: "reviewing", label: "검토 중" });
    expect(docStatusView({ status: "finalized", source: "run" })).toEqual({ tone: "done", label: "마무리 완료" });
    expect(docStatusView({ status: "failed", source: "run" })?.tone).toBe("writing"); // 멈춤·실패는 상태 이름
    expect(docStatusView({ status: "failed", source: "run" })?.label).not.toBe("작성 중");
    expect(docStatusView({ status: "done", status_label: "완료", source: "doc" })).toEqual({ tone: "done", label: "완료" });
    expect(docStatusView({ status: "draft", source: "doc" })).toEqual({ tone: "writing", label: "작성 중" });
    expect(docStatusView({ status: "", source: "doc" })).toBeNull();
  });

  it("단계 진행률·색, 문서 종류 유무", () => {
    expect([0, 2, 4].map((at) => stagePercent(steps(at)))).toEqual([20, 60, 100]);
    expect(stagePercent(undefined)).toBe(0);
    expect(["proposal", "running", "done", undefined].map(stageTone)).toEqual(["writing", "reviewing", "done", "writing"]);
    expect(hasKind(ALPHA, "proposal")).toBe(true);
    expect(hasKind(BETA, "proposal")).toBe(false);
  });
});

describe("내 과제 (/projects)", () => {
  it("과제마다 현재 단계·다음 기한·문서 수·최근 수정 (axe 0)", async () => {
    const { container } = open("/projects");
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제" })).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "과제 목록" });
    const rows = within(list).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    const alpha = within(rows[0]!);
    expect(alpha.getByRole("link", { name: "선로 배수 개선 연구" })).toHaveAttribute("href", `/projects/${ALPHA.id}`);
    expect(alpha.getByText("현재 단계: 계획")).toBeInTheDocument();
    expect(alpha.getByText("다음 기한: 착수 보고 2027. 1. 20. (D-32)")).toBeInTheDocument();
    expect(alpha.getByText("문서 3건")).toBeInTheDocument();
    expect(alpha.getByRole("progressbar", { name: "선로 배수 개선 연구 과제 단계" })).toHaveAttribute("aria-valuenow", "60");
    const beta = within(rows[1]!);
    expect(beta.getByRole("link", { name: "제목 미정" })).toBeInTheDocument();
    expect(beta.getByText("다음 기한 없음")).toBeInTheDocument();
    expect(beta.getByText("문서 0건")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "새 제안서" })).toHaveAttribute("href", "/new");
    expect(container.textContent).not.toMatch(/p-aaaaaaaaaaaa|d-aaaaaaaaaaaa|\brun\b/i); // 내부 번호·"run" 없음
    await expectNoA11yViolations(container);
  });

  it("과제가 없으면 안내, 오류면 다시 시도", async () => {
    const empty = open("/projects", { "/v1/projects": { projects: [], stages: STAGES } });
    expect(await screen.findByText("아직 과제가 없습니다")).toBeInTheDocument();
    empty.unmount();
    open("/projects", { "/v1/projects": () => problem(503, "잠시 뒤 다시 시도해 주십시오.") });
    expect(await screen.findByRole("alert")).toHaveTextContent("잠시 뒤 다시 시도해 주십시오.");
  });

  it("[새 과제] — 제목을 넣으면 만들고 그 과제 폴더로 간다", async () => {
    const created = { ...BETA, id: "p-cccccccccccc", title: "직접 만든 과제" };
    const { calls } = open("/projects", {
      "/v1/projects": (init?: RequestInit) => (init?.method === "POST" ? { project: created, stages: STAGES } : { projects: [ALPHA], stages: STAGES }),
      "/v1/projects/p-cccccccccccc": { project: created, stages: STAGES },
    });
    await userEvent.click(await screen.findByRole("button", { name: "새 과제" }));
    const form = screen.getByRole("form", { name: "새 과제 만들기" });
    expect(within(form).getByRole("button", { name: "과제 만들기" })).toBeDisabled();
    await userEvent.type(within(form).getByLabelText("과제 제목"), "직접 만든 과제");
    await userEvent.click(within(form).getByRole("button", { name: "과제 만들기" }));
    expect(await screen.findByRole("heading", { level: 1, name: "직접 만든 과제" })).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ title: "직접 만든 과제" });
  });
});

describe("과제 폴더 (/projects/:id)", () => {
  it("제목·단계·날짜·기한(다음 기한 강조·근거)·문서 (axe 0)", async () => {
    const { container } = open(`/projects/${ALPHA.id}`);
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 개선 연구" })).toBeInTheDocument();
    const stageList = screen.getByRole("list", { name: "선로 배수 개선 연구 과제 단계" });
    expect(within(stageList).getAllByRole("listitem").map((li) => li.getAttribute("data-state"))).toEqual(["done", "done", "current", "todo", "todo"]);
    expect(within(stageList).getByText("계획").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.getByLabelText("착수일")).toHaveValue("");
    expect(screen.getByLabelText("완료예정일")).toHaveValue("2027-03-01");

    const deadlines = within(screen.getByRole("list", { name: "기한 목록" })).getAllByRole("listitem");
    expect(deadlines.map((li) => li.getAttribute("data-next"))).toEqual([null, "true", null]);
    expect(within(deadlines[1]!).getByText("다음 기한")).toBeInTheDocument();
    expect(within(deadlines[1]!).getByText("근거: 세칙 제27조")).toBeInTheDocument();
    expect(deadlines[1]).toHaveTextContent("2027. 1. 20.");
    expect(deadlines[1]).toHaveTextContent("D-32");
    expect(deadlines[0]).toHaveTextContent("18일 지남");

    const docs = within(screen.getByRole("list", { name: "문서 목록" })).getAllByRole("listitem");
    expect(docs).toHaveLength(3);
    // 제안서 — 과제 폴더가 등록한 주소로 연다
    expect(within(docs[0]!).getByText("제안서")).toBeInTheDocument();
    expect(within(docs[0]!).getByText("작성 중")).toBeInTheDocument();
    expect(within(docs[0]!).getByRole("link", { name: /제안서 열기/ })).toHaveAttribute("href", `/runs/${RUN_ID}`);
    // 연구계획서 — 그 문서를 만드는 기능이 등록한 이름·주소
    expect(within(docs[1]!).getByText("연구계획서(세칙 별지 3)")).toBeInTheDocument();
    expect(within(docs[1]!).getByText("완료")).toBeInTheDocument();
    expect(within(docs[1]!).getByRole("link", { name: /열기/ })).toHaveAttribute("href", "/plans/d-aaaaaaaaaaaa");
    // 모르는 종류 — 서버가 준 이름으로 줄만 보이고 깨지지 않는다
    expect(within(docs[2]!).getByText("문서")).toBeInTheDocument();
    expect(within(docs[2]!).getByText("나중에 생길 문서")).toBeInTheDocument();
    expect(within(docs[2]!).queryByRole("link")).toBeNull();
    expect(screen.queryByRole("button", { name: "과제 지우기" })).toBeNull(); // 문서가 있으면 지우기 없음
    expect(container.textContent).not.toMatch(/p-aaaaaaaaaaaa|d-aaaaaaaaaaaa|20261201090000|\brun\b/i);
    await expectNoA11yViolations(container);
  });

  it("기능이 등록한 동작 버튼·패널 — 순서·사번 계정 전용·when", async () => {
    const staff = open(`/projects/${ALPHA.id}`);
    const actions = within(await screen.findByRole("group", { name: "이 과제에서 할 수 있는 일" })).getAllByRole("link");
    expect(actions.map((a) => a.textContent)).toEqual(["타당성 검토서 만들기", "연구계획서 만들기"]);
    expect(actions[1]).toHaveAttribute("href", `/plans/new?project=${ALPHA.id}`);
    expect(await screen.findByText("공유 패널")).toBeInTheDocument(); // 나눠 받은 패널
    expect(screen.getByText("예상 성과 패널 — 문서 3건")).toBeInTheDocument();
    const panels = [...staff.container.querySelectorAll("[data-panel]")].map((el) => el.getAttribute("data-panel"));
    expect(panels).toEqual(["shares", "outcomes"]);
    staff.unmount();

    setSession("c3", "guest", "공용 계정"); // 사번 계정 전용 동작·패널은 보이지 않는다
    const guest = open(`/projects/${ALPHA.id}`);
    const shown = within(await screen.findByRole("group", { name: "이 과제에서 할 수 있는 일" })).getAllByRole("link");
    expect(shown.map((a) => a.textContent)).toEqual(["연구계획서 만들기"]);
    expect(screen.queryByText("공유 패널")).toBeNull();
    guest.unmount();

    open(`/projects/${BETA.id}`); // 제안서가 없는 과제 — when 에 걸린 동작은 없다
    expect(await screen.findByText("아직 문서가 없습니다")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "연구계획서 만들기" })).toBeNull();
  });

  it("서버가 끈 기능의 동작 버튼·패널·문서 열기는 보이지 않는다", async () => {
    open(`/projects/${ALPHA.id}`, {}, { status: "ok", features: { projects: true, plans: false, outcomes: false } });
    const docs = within(await screen.findByRole("list", { name: "문서 목록" })).getAllByRole("listitem");
    expect(within(docs[1]!).getByText("연구계획서")).toBeInTheDocument(); // 서버가 준 이름으로
    expect(within(docs[1]!).queryByRole("link")).toBeNull();
    expect(screen.queryByRole("link", { name: "연구계획서 만들기" })).toBeNull();
    expect(screen.queryByText(/예상 성과 패널/)).toBeNull();
    expect(await screen.findByText("공유 패널")).toBeInTheDocument();
  });

  it("완료예정일을 넣으면 저장하고 다음 기한이 보인다, 지우면 null 을 보낸다", async () => {
    const dated = { ...BETA, due_on: "2027-06-30", deadlines: [{ ...DUE, date: "2027-06-30", days_left: 193 }], next_deadline: { ...DUE, date: "2027-06-30", days_left: 193 } };
    const { calls } = open(`/projects/${BETA.id}`, {
      [`/v1/projects/${BETA.id}`]: (init?: RequestInit) => {
        if (init?.method !== "PATCH") return { project: BETA, stages: STAGES };
        const sent = JSON.parse(String(init.body)) as { due_on?: string | null };
        return { project: sent.due_on ? dated : BETA, stages: STAGES };
      },
    });
    expect(await screen.findByText("완료예정일을 넣으면 여기에 기한이 보입니다.")).toBeInTheDocument();
    const due = screen.getByLabelText("완료예정일");
    await userEvent.type(due, "2027-06-30");
    const next = within(await screen.findByRole("list", { name: "기한 목록" })).getByRole("listitem");
    expect(next).toHaveAttribute("data-next", "true");
    expect(next).toHaveTextContent("완료예정일");
    expect(next).toHaveTextContent("2027. 6. 30.");
    expect(next).toHaveTextContent("D-193");
    await userEvent.clear(screen.getByLabelText("완료예정일"));
    await screen.findByText("완료예정일을 넣으면 여기에 기한이 보입니다.");
    const bodies = calls.filter((c) => c.init?.method === "PATCH").map((c) => JSON.parse(String(c.init?.body)));
    expect(bodies).toEqual([{ due_on: "2027-06-30" }, { due_on: null }]);
  });

  it("제목 고치기 — 바뀐 제목만 보낸다, 서버가 거절하면 그 문구를 보인다", async () => {
    const { calls } = open(`/projects/${BETA.id}`, {
      [`/v1/projects/${BETA.id}`]: (init?: RequestInit) => {
        if (init?.method !== "PATCH") return { project: BETA, stages: STAGES };
        const sent = JSON.parse(String(init.body)) as { title?: string };
        if (sent.title === "거절") return problem(422, "과제 정보를 확인해 주십시오.");
        return { project: { ...BETA, title: sent.title }, stages: STAGES };
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "제목 고치기" }));
    const form = screen.getByRole("form", { name: "과제 제목 고치기" });
    await userEvent.type(within(form).getByLabelText("과제 제목"), "새 이름");
    await userEvent.click(within(form).getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("heading", { level: 1, name: "새 이름" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "제목 고치기" }));
    const again = screen.getByRole("form", { name: "과제 제목 고치기" });
    await userEvent.clear(within(again).getByLabelText("과제 제목"));
    await userEvent.type(within(again).getByLabelText("과제 제목"), "거절");
    await userEvent.click(within(again).getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("과제 정보를 확인해 주십시오.");
    const bodies = calls.filter((c) => c.init?.method === "PATCH").map((c) => JSON.parse(String(c.init?.body)));
    expect(bodies).toEqual([{ title: "새 이름" }, { title: "거절" }]);
  });

  it("빈 과제는 한 번 더 확인하고 지운 뒤 내 과제로 돌아간다", async () => {
    const { calls } = open(`/projects/${BETA.id}`, {
      [`/v1/projects/${BETA.id}`]: (init?: RequestInit) => (init?.method === "DELETE" ? new Response(null, { status: 204 }) : { project: BETA, stages: STAGES }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "과제 지우기" }));
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(false); // 한 번 더 확인
    await userEvent.click(within(screen.getByRole("group", { name: "과제 지우기 확인" })).getByRole("button", { name: "지우기" }));
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제" })).toBeInTheDocument();
    expect(calls.some((c) => c.init?.method === "DELETE")).toBe(true);
  });

  it("남의 과제·없는 과제는 오류 화면이 아니라 안내", async () => {
    open("/projects/p-zzzzzzzzzzzz", { "/v1/projects/p-zzzzzzzzzzzz": () => problem(404, "과제를 찾을 수 없습니다.") });
    expect(await screen.findByText("과제를 찾을 수 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "내 과제로" })).toHaveAttribute("href", "/projects");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

describe("/runs 넘기기", () => {
  it("과제 폴더가 켜져 있으면 내 과제로 넘어간다 (제안서 목록은 부르지 않는다)", async () => {
    const { calls } = open("/runs");
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제" })).toBeInTheDocument();
    expect(calls.some((c) => c.url.startsWith("/v1/runs"))).toBe(false);
  });

  it("스위치 칸이 없는 옛 서버·조회 실패도 켜진 것으로 본다", async () => {
    const old = open("/runs", {}, { status: "ok" });
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제" })).toBeInTheDocument();
    old.unmount();
    open("/runs", { "/healthz": () => new Response("down", { status: 503 }) });
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제" })).toBeInTheDocument();
  });

  it("서버가 과제 폴더를 껐으면 종전 내 제안서 목록을 그대로 그리고, /projects 는 안내만", async () => {
    const off = { status: "ok", features: { projects: false } };
    const runs = open("/runs", { "/v1/runs": { runs: [] } }, off);
    expect(await screen.findByRole("heading", { level: 1, name: "내 제안서" })).toBeInTheDocument();
    expect(await screen.findByText("아직 만든 제안서가 없습니다")).toBeInTheDocument();
    expect(runs.calls.some((c) => c.url.startsWith("/v1/projects"))).toBe(false);
    runs.unmount();
    const blocked = open("/projects", {}, off);
    expect(await screen.findByTestId("feature-off")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "내 과제" })).toBeNull();
    expect(blocked.calls.some((c) => c.url.startsWith("/v1/projects"))).toBe(false);
  });
});

describe("이 앱의 등록", () => {
  it("내 과제는 `projects` 자리, 내 제안서는 그 자리의 대신 보일 항목", () => {
    expect(appRegistry.menu.projects?.entry).toMatchObject({ to: "/projects", label: "내 과제" });
    expect(appRegistry.menuFallback.projects?.entry).toMatchObject({ to: "/runs", label: "내 제안서", fallback: true });
    expect(projectsFeature.id).toBe("projects"); // 서버 스위치(`/healthz features.projects`)와 같은 이름
  });
});
