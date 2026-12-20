/** 기한 관리 (ADR 0096) — 과제 폴더 패널(근거 조항·생략 가능·덧붙임·날짜 없음 안내), 내 과제 기한 화면·계산 방법,
 *  과제 폴더에 꽂히는 자리, 서버가 끈 경우. 자료는 모두 지어낸 것이다. 남은 날은 서버 값을 그대로 보인다. */
import { screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import type { ProjectRef } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "@/features/projects/feature";
import { feature as runsFeature } from "@/features/runs/feature";
import type { DeadlineBoard, DeadlineRules, ProjectDeadlines, ResearchDeadline } from "./api";
import { feature } from "./feature";

const PID = "p-aaaaaaaaaaaa";
const STAGES = [{ key: "proposal", label: "제안" }];
const KICKOFF: ResearchDeadline = {
  key: "kickoff",
  kind: "kickoff",
  label: "착수보고회",
  date: "2026-12-31",
  days_left: 12,
  basis: "세칙 제27조①",
  optional: false,
  note: "",
};
const MIDTERM: ResearchDeadline = {
  key: "midterm",
  kind: "midterm",
  label: "중간보고회",
  date: "2027-03-31",
  days_left: 102,
  basis: "세칙 제29조①",
  optional: true,
  note: "연구기간이 6개월 이내라 생략할 수 있음.",
  reference: { label: "50% 경과 시점", date: "2027-03-01" },
};
const PAST: ResearchDeadline = { ...KICKOFF, key: "progress_2026q3", kind: "progress", label: "분기 진도보고 (2026년 3분기)", date: "2026-10-05", days_left: -75, basis: "수행기준 제20조①" };
const NOTES = ["주말·공휴일 보정 없음 — 규정에 보정 규칙이 없어 계산한 날짜 그대로 보여 줍니다."];
const TABLE: ProjectDeadlines = { project_id: PID, started_on: "2026-12-01", due_on: "2027-05-31", today: "2026-12-19", deadlines: [PAST, KICKOFF, MIDTERM], hint: "", notes: NOTES };
const PROJECT: ProjectRef = {
  id: PID,
  title: "지어낸 배수 개선 과제",
  started_on: "2026-12-01",
  due_on: "2027-05-31",
  stage: "running",
  stage_label: "수행",
  stage_steps: [],
  documents: [],
  deadlines: [],
  next_deadline: null,
};
const BOARD: DeadlineBoard = {
  today: "2026-12-19",
  deadlines: [
    { ...KICKOFF, project_id: PID, project_title: "지어낸 배수 개선 과제" },
    { ...MIDTERM, project_id: "p-bbbbbbbbbbbb", project_title: "" },
  ],
  undated: [{ project_id: "p-cccccccccccc", project_title: "날짜 없는 과제", hint: "착수일·완료예정일을 넣으면 기한을 계산합니다." }],
  truncated: false,
  notes: NOTES,
};
const RULES: DeadlineRules = {
  rules: [
    { kind: "kickoff", label: "착수보고회", formula: "착수일 + 30일", basis: "세칙 제27조①", needs: ["started_on"], app_reading: "" },
    { kind: "midterm", label: "중간보고회", formula: "연구기간 50% 경과 시점 + 30일", basis: "세칙 제29조①", needs: ["started_on", "due_on"], app_reading: "앱은 그 시점 뒤 30일째 날을 기한으로 봅니다." },
    { kind: "completion_report", label: "연구완료보고서 제출", formula: "완료예정일 − 5일", basis: "세칙 제31조①", needs: ["due_on"], app_reading: "세칙 제30조②의 '종료 후 30일 이내 통보'는 제출과 다른 행위라 기한으로 넣지 않습니다." },
  ],
  notes: NOTES,
};

const REG = buildRegistry([projectsFeature, runsFeature, feature]);

function App() {
  return (
    <RegistryProvider registry={REG}>
      <Routes>
        {featureRoutes(REG.routes)}
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>
    </RegistryProvider>
  );
}

function open(route: string, routes: Parameters<typeof mockFetch>[0] = {}, features: Record<string, boolean> = { projects: true, deadlines: true }) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features },
    [`/v1/projects/${PID}`]: { project: PROJECT, stages: STAGES },
    [`/v1/deadlines/projects/${PID}`]: TABLE,
    "/v1/deadlines/rules": RULES,
    "/v1/deadlines": BOARD,
    ...routes,
  });
  return { ...fetched, ...renderWithProviders(<App />, { route }) };
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("과제 폴더 패널", () => {
  it("기한 표 — 이름·날짜·남은 날(서버 값)·근거 조항·생략 가능·덧붙임, 지난 기한은 흐리게 (axe 0)", async () => {
    const { container } = open(`/projects/${PID}`);
    const table = await screen.findByRole("table", { name: "규정 기한과 근거 조항 표" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    const kickoff = within(rows[1]!);
    expect(kickoff.getByRole("rowheader")).toHaveTextContent("착수보고회");
    expect(rows[1]).toHaveTextContent("2026. 12. 31.");
    expect(rows[1]).toHaveTextContent("D-12");
    expect(rows[1]).toHaveTextContent("세칙 제27조①");
    expect(rows[2]).toHaveTextContent("생략 가능");
    expect(rows[2]).toHaveTextContent("연구기간이 6개월 이내라 생략할 수 있음.");
    // 기준일은 화면의 다른 날짜와 같은 꼴
    expect(within(rows[2]!).getByTestId("deadline-reference")).toHaveTextContent("50% 경과 시점 2027. 3. 1.");
    expect(rows[2]).not.toHaveTextContent("2027-03-01");
    expect(rows[0]).toHaveAttribute("data-past", "true");
    expect(rows[0]).toHaveTextContent("75일 지남");
    expect(screen.getByText(NOTES[0]!)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "기한 계산 방법" })).toHaveAttribute("href", "/deadlines#rules");
    // 과제 폴더의 동작 버튼 — 내 과제 전체 기한
    expect(screen.getByRole("link", { name: "내 과제 전체 기한 보기" })).toHaveAttribute("href", "/deadlines");
    expect(container.querySelector('[data-panel="deadlines"]')).not.toBeNull();
    await expectNoA11yViolations(container);
  });

  it("날짜가 없으면 표 대신 안내", async () => {
    open(`/projects/${PID}`, {
      [`/v1/deadlines/projects/${PID}`]: { ...TABLE, started_on: null, due_on: null, deadlines: [], hint: "착수일·완료예정일을 넣으면 기한을 계산합니다." },
    });
    expect(await screen.findByTestId("deadline-hint")).toHaveTextContent("착수일·완료예정일을 넣으면 기한을 계산합니다.");
    expect(screen.queryByRole("table", { name: "규정 기한과 근거 조항 표" })).toBeNull();
  });

  it("기한 표를 못 읽으면 그 자리에만 안내", async () => {
    open(`/projects/${PID}`, { [`/v1/deadlines/projects/${PID}`]: () => problem(503, "잠시 뒤 다시 시도해 주십시오.") });
    expect(await screen.findByRole("alert")).toHaveTextContent("잠시 뒤 다시 시도해 주십시오.");
    expect(screen.getByRole("heading", { level: 1, name: "지어낸 배수 개선 과제" })).toBeInTheDocument();
  });

  it("서버가 기한 기능을 끄면 패널·동작 버튼이 없다", async () => {
    const { calls, container } = open(`/projects/${PID}`, {}, { projects: true, deadlines: false });
    expect(await screen.findByRole("heading", { level: 1, name: "지어낸 배수 개선 과제" })).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.url === "/healthz")).toBe(true));
    expect(container.querySelector('[data-panel="deadlines"]')).toBeNull();
    expect(screen.queryByRole("link", { name: "내 과제 전체 기한 보기" })).toBeNull();
    expect(calls.some((c) => c.url.startsWith("/v1/deadlines"))).toBe(false);
  });
});

describe("내 과제 기한 (/deadlines)", () => {
  it("다가오는 기한(과제 링크)·날짜 없는 과제·계산 방법 (axe 0)", async () => {
    const { container } = open("/deadlines");
    expect(await screen.findByRole("heading", { level: 1, name: "내 과제 기한" })).toBeInTheDocument();
    const table = await screen.findByRole("table", { name: "다가오는 기한 표" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByRole("link", { name: "지어낸 배수 개선 과제" })).toHaveAttribute("href", `/projects/${PID}`);
    expect(within(rows[1]!).getByRole("link", { name: "제목 미정" })).toHaveAttribute("href", "/projects/p-bbbbbbbbbbbb");
    expect(rows[1]).toHaveTextContent("생략 가능");
    const undated = screen.getByRole("list", { name: "날짜가 모자란 과제" });
    expect(within(undated).getByRole("link", { name: "날짜 없는 과제" })).toBeInTheDocument();
    const rules = await screen.findByRole("table", { name: "기한 계산 방법 표" });
    expect(rules).toHaveTextContent("착수일 + 30일");
    expect(rules).toHaveTextContent("세칙 제29조①");
    expect(rules).toHaveTextContent("앱은 그 시점 뒤 30일째 날을 기한으로 봅니다.");
    expect(rules).toHaveTextContent("세칙 제30조②");
    expect(container.textContent).not.toMatch(/p-[a-z0-9]{12}|kickoff|midterm|\brun\b/i); // 내부 번호·코드 없음
    await expectNoA11yViolations(container);
  });

  it("다가오는 기한이 없으면 안내와 내 과제 링크", async () => {
    open("/deadlines", { "/v1/deadlines": { ...BOARD, deadlines: [], undated: [] } });
    expect(await screen.findByText("다가오는 기한이 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "내 과제로" })).toHaveAttribute("href", "/projects");
  });
});
