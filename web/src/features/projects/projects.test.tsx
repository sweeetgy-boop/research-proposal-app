/** 내 과제·과제 폴더 (ADR 0092) — 목록, 폴더(단계·날짜·기한·문서), 기능이 등록한 동작 버튼·패널,
 *  모르는 문서 종류, `/runs` 넘기기. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { FeatureManifest, ProjectRef } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, registry as appRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { keys } from "@/api/hooks";
import { projectKeys } from "./api";
import { feature as projectsFeature } from "./feature";
import { feature as runsFeature } from "@/features/runs/feature";
import { dateInRange, daysLeftText, docStatusView, formatDay, nextDeadlineText, projectTitle, stagePercent } from "./model";
import { stageTone } from "./model";

const STAGES = [
  { key: "proposal", label: "제안" },
  { key: "review", label: "검토" },
  { key: "plan", label: "계획" },
  { key: "running", label: "수행" },
  { key: "done", label: "완료" },
];
const steps = (at: number) =>
  STAGES.map((s, i) => ({ ...s, state: (i < at ? "past" : i === at ? "current" : "todo") as "past" | "current" | "todo" }));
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
  });

  it("보낼 만한 날짜 — YYYY-MM-DD 꼴이고 2000~2100 안 (입력 도중의 값은 보내지 않는다)", () => {
    expect(["2000-01-01", "2027-12-31", "2100-12-31"].every(dateInRange)).toBe(true);
    expect(["0002-12-31", "0202-01-01", "1999-12-31", "2101-01-01", "", "2027-1-1", "내일"].some(dateInRange)).toBe(false);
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
    const stageItems = within(stageList).getAllByRole("listitem");
    expect(stageItems.map((li) => li.getAttribute("data-state"))).toEqual(["past", "past", "current", "todo", "todo"]);
    // 지나온 단계에 완료 표시(✓)를 붙이지 않는다 — 지금 단계만 강조한다
    expect(stageList.querySelector("svg")).toBeNull();
    expect(stageItems.filter((li) => li.getAttribute("aria-current") === "step")).toHaveLength(1);
    expect(stageList.textContent).not.toMatch(/지남|완료됨|끝/);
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

  /** 날짜 저장 요청의 몸통들 */
  const patches = (calls: { init?: RequestInit }[]) => calls.filter((c) => c.init?.method === "PATCH").map((c) => JSON.parse(String(c.init?.body)));
  const DATED = { ...BETA, due_on: "2027-06-30", deadlines: [{ ...DUE, date: "2027-06-30", days_left: 193 }], next_deadline: { ...DUE, date: "2027-06-30", days_left: 193 } };

  it("날짜는 치는 동안 저장하지 않는다 — 칸을 벗어날 때 한 번, 지우면 null 을 보낸다", async () => {
    const { calls } = open(`/projects/${BETA.id}`, {
      [`/v1/projects/${BETA.id}`]: (init?: RequestInit) => {
        if (init?.method !== "PATCH") return { project: BETA, stages: STAGES };
        const sent = JSON.parse(String(init.body)) as { due_on?: string | null };
        return { project: sent.due_on ? DATED : BETA, stages: STAGES };
      },
    });
    expect(await screen.findByText("완료예정일을 넣으면 여기에 기한이 보입니다.")).toBeInTheDocument();
    const due = screen.getByLabelText("완료예정일");
    await userEvent.type(due, "2027-06-30");
    expect(due).toHaveValue("2027-06-30");
    expect(patches(calls)).toEqual([]); // 아직 칸 안 — 저장하지 않았다
    await userEvent.tab(); // 칸을 벗어난다
    const next = within(await screen.findByRole("list", { name: "기한 목록" })).getByRole("listitem");
    expect(next).toHaveAttribute("data-next", "true");
    expect(next).toHaveTextContent("완료예정일");
    expect(next).toHaveTextContent("2027. 6. 30.");
    expect(next).toHaveTextContent("D-193");
    expect(patches(calls)).toEqual([{ due_on: "2027-06-30" }]);

    await userEvent.click(screen.getByLabelText("완료예정일"));
    await userEvent.tab(); // 바꾸지 않고 벗어나면 저장하지 않는다
    expect(patches(calls)).toHaveLength(1);

    await userEvent.clear(screen.getByLabelText("완료예정일"));
    await userEvent.tab();
    await screen.findByText("완료예정일을 넣으면 여기에 기한이 보입니다.");
    expect(patches(calls)).toEqual([{ due_on: "2027-06-30" }, { due_on: null }]);
  });

  it("Enter 로도 저장한다, 저장하는 동안 칸을 막지 않는다", async () => {
    let release: (v: unknown) => void = () => undefined;
    const gate = new Promise((resolve) => {
      release = resolve;
    });
    const { calls } = open(`/projects/${BETA.id}`, {
      [`/v1/projects/${BETA.id}`]: (init?: RequestInit) => (init?.method === "PATCH" ? gate.then(() => ({ project: DATED, stages: STAGES })) : { project: BETA, stages: STAGES }),
    });
    const due = await screen.findByLabelText("완료예정일");
    await userEvent.type(due, "2027-06-30{Enter}");
    await waitFor(() => expect(patches(calls)).toEqual([{ due_on: "2027-06-30" }]));
    // 응답을 기다리는 동안에도 두 칸 모두 쓸 수 있다 (막으면 치던 글자가 버려진다)
    expect(screen.getByLabelText("완료예정일")).toBeEnabled();
    expect(screen.getByLabelText("착수일")).toBeEnabled();
    release(null);
    expect(await screen.findByRole("list", { name: "기한 목록" })).toBeInTheDocument();
    expect(screen.getByLabelText("완료예정일")).toHaveValue("2027-06-30");
  });

  it("범위(2000~2100) 밖의 날짜는 보내지 않고 안내한다 — 입력 도중의 값이 저장되지 않는다", async () => {
    const { calls } = open(`/projects/${BETA.id}`);
    const start = await screen.findByLabelText("착수일");
    for (const bad of ["0002-12-31", "1999-12-31", "2101-01-01"]) {
      await userEvent.clear(start);
      await userEvent.type(start, bad);
      await userEvent.tab();
      expect(await screen.findByText("2000년부터 2100년 사이의 날짜로 적어 주십시오.")).toBeInTheDocument();
      expect(start).toHaveAttribute("aria-invalid", "true");
    }
    expect(patches(calls)).toEqual([]);
    // 고쳐 적으면 안내가 걷히고 저장된다
    await userEvent.clear(start);
    await userEvent.type(start, "2027-01-04");
    await userEvent.tab();
    await waitFor(() => expect(patches(calls)).toEqual([{ started_on: "2027-01-04" }]));
    expect(screen.queryByText("2000년부터 2100년 사이의 날짜로 적어 주십시오.")).toBeNull();
  });

  it("덜 적은 날짜로 칸을 벗어나면 지우기로 보지 않는다 — 있던 날짜가 지워지지 않는다", async () => {
    const { calls } = open(`/projects/${ALPHA.id}`);
    const due = (await screen.findByLabelText("완료예정일")) as HTMLInputElement;
    expect(due).toHaveValue("2027-03-01");
    // 브라우저는 연·월·일 가운데 일부만 적힌 동안 값은 비고 `validity.badInput` 이 참이다
    await userEvent.clear(due);
    Object.defineProperty(due, "validity", { configurable: true, value: { badInput: true } });
    await userEvent.tab();
    expect(await screen.findByText("날짜를 끝까지 적어 주십시오.")).toBeInTheDocument();
    expect(patches(calls)).toEqual([]);
  });

  it("서버가 날짜를 거절하면 그 문구를 보이고 적은 값은 칸에 남는다", async () => {
    open(`/projects/${ALPHA.id}`, {
      [`/v1/projects/${ALPHA.id}`]: (init?: RequestInit) => (init?.method === "PATCH" ? problem(422, "완료예정일이 착수일보다 빠릅니다.") : { project: ALPHA, stages: STAGES }),
    });
    const due = await screen.findByLabelText("완료예정일");
    await userEvent.clear(due);
    await userEvent.type(due, "2026-01-01");
    await userEvent.tab();
    expect(await screen.findByRole("alert")).toHaveTextContent("완료예정일이 착수일보다 빠릅니다.");
    expect(screen.getByLabelText("완료예정일")).toHaveValue("2026-01-01");
  });

  it("문서가 없을 때의 안내 — '아래 동작' 문구는 동작 버튼이 있을 때만", async () => {
    const bare = buildRegistry([projectsFeature, runsFeature]); // 동작을 등록한 기능이 없는 앱
    mockFetch({ "/healthz": { status: "ok" }, [`/v1/projects/${BETA.id}`]: { project: BETA, stages: STAGES } });
    const plain = renderWithProviders(
      <RegistryProvider registry={bare}>
        <Routes>{featureRoutes(bare.routes)}</Routes>
      </RegistryProvider>,
      { route: `/projects/${BETA.id}` },
    );
    expect(await screen.findByText("아직 문서가 없습니다")).toBeInTheDocument();
    expect(screen.queryByText(/아래 동작으로 문서를 더합니다/)).toBeNull();
    plain.unmount();
    open(`/projects/${BETA.id}`); // 사번 계정 — 타당성 검토서 만들기(사번 계정 전용)가 보인다
    expect(await screen.findByText(/아래 동작으로 문서를 더합니다/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "타당성 검토서 만들기" })).toBeInTheDocument();
  });

  it("패널 하나가 실패해도(코드를 받지 못함·그리다 오류) 그 자리에만 안내 — 다른 패널과 폴더는 그대로", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const Boom = (): never => {
      throw new Error("사용자 글이 섞인 오류 문구");
    };
    const reg = buildRegistry([
      projectsFeature,
      runsFeature,
      { id: "broken", projectPanels: [{ id: "broken", element: Boom, order: 10 }] },
      { id: "missing", projectPanels: [{ id: "missing", lazy: () => Promise.reject(new Error("chunk 404")), order: 20 }] },
      { id: "outcomes", projectPanels: [{ id: "outcomes", element: Outcomes, order: 30 }] },
    ]);
    mockFetch({ "/healthz": { status: "ok" }, [`/v1/projects/${ALPHA.id}`]: { project: ALPHA, stages: STAGES } });
    const { container } = renderWithProviders(
      <RegistryProvider registry={reg}>
        <Routes>{featureRoutes(reg.routes)}</Routes>
      </RegistryProvider>,
      { route: `/projects/${ALPHA.id}` },
    );
    expect(await screen.findByText("예상 성과 패널 — 문서 3건")).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByText(/이 부분을 불러오지 못했습니다/)).toHaveLength(2));
    expect(screen.getByRole("heading", { level: 1, name: "선로 배수 개선 연구" })).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "문서 목록" })).toBeInTheDocument();
    expect([...container.querySelectorAll("[data-panel]")].map((el) => el.getAttribute("data-panel"))).toEqual(["broken", "missing", "outcomes"]);
    expect(container.textContent).not.toContain("사용자 글이 섞인 오류 문구"); // 오류 문구는 화면에 내보내지 않는다
    quiet.mockRestore();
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

describe("캐시 키", () => {
  it("과제의 키는 제안서 목록 키 아래 — 제안서를 만들어 그 키가 무효가 되면 과제 목록도 새로 읽는다", async () => {
    expect(projectKeys.all.slice(0, keys.runs.length)).toEqual([...keys.runs]);
    expect(projectKeys.one("p-aaaaaaaaaaaa").slice(0, keys.runs.length)).toEqual([...keys.runs]);
    expect(projectKeys.all).not.toEqual([...keys.runs]); // 제안서 목록과 같은 키는 아니다(자료가 섞이지 않는다)
    const { calls, qc } = open("/projects");
    await screen.findByRole("list", { name: "과제 목록" });
    const count = () => calls.filter((c) => c.url === "/v1/projects").length;
    const before = count();
    await qc.invalidateQueries({ queryKey: keys.runs }); // 제안서를 만들면 앱이 하는 일(useSubmitRun)
    await waitFor(() => expect(count()).toBe(before + 1));
  });
});

describe("이 앱의 등록", () => {
  it("내 과제는 `projects` 자리, 내 제안서는 그 자리의 대신 보일 항목", () => {
    expect(appRegistry.menu.projects?.entry).toMatchObject({ to: "/projects", label: "내 과제" });
    expect(appRegistry.menuFallback.projects?.entry).toMatchObject({ to: "/runs", label: "내 제안서", fallback: true });
    expect(projectsFeature.id).toBe("projects"); // 서버 스위치(`/healthz features.projects`)와 같은 이름
  });
});
