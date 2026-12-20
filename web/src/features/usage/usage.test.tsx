/** 사용 실적 (ADR 0101) — 칸 이름·기간 계산, 등록(관리자 탭 order 20), 탭 화면(숫자·표·빈칸·조회는 [조회] 때만). 숫자는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { feature as adminFeature } from "@/features/admin/feature";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { usagePath, type UsageReport } from "./api";
import { feature } from "./feature";
import { barPercents, bucketLabel, crossesYear, daysBetween, kstToday, lastDays, periodProblem, workDocTotal } from "./model";
import { FEATURE_NOTES, NO_FEEDBACK, NO_WORK_DOCS, PRIVACY_NOTE } from "./text";

const KINDS: [string, string][] = [
  ["proposal", "제안서"],
  ["feasibility_review", "타당성 검토서"],
  ["research_plan", "연구계획서"],
  ["trend_report", "연구동향보고서"],
];

function report(over: Partial<UsageReport> = {}): UsageReport {
  return {
    period: { since: "2026-12-14", until: "2026-12-16", group: "day", days: 3 },
    include_test: false,
    work_docs: true,
    users: { total: 3, staff: 2, guest: 1, admin: 0 },
    proposals: { created: 4, finalized: 1 },
    documents: KINDS.map(([kind, label], i) => ({ kind, label, count: i === 0 ? 4 : i })),
    features: [
      { feature: "proposal", label: "새 제안서", count: 4 },
      { feature: "similar", label: "유사과제 확인", count: null },
      { feature: "plans", label: "연구계획서", count: 2 },
      { feature: "deadlines", label: "기한 관리", count: null },
    ],
    feedback: { bug: 2, idea: 5 },
    series: [
      { start: "2026-12-14", end: "2026-12-14", users: 1, proposals: 2, documents: 0 },
      { start: "2026-12-15", end: "2026-12-15", users: 0, proposals: 0, documents: 0 },
      { start: "2026-12-16", end: "2026-12-16", users: 2, proposals: 2, documents: 6 },
    ],
    ...over,
  };
}

describe("계산", () => {
  it("칸 이름 — 일·주·월(잘린 달은 날짜를 붙인다)", () => {
    expect(bucketLabel({ start: "2026-12-14", end: "2026-12-14" }, "day")).toBe("12. 14.(월)");
    expect(bucketLabel({ start: "2026-12-14", end: "2026-12-20" }, "week")).toBe("12. 14.~12. 20.");
    expect(bucketLabel({ start: "2026-12-01", end: "2026-12-31" }, "month")).toBe("2026년 12월");
    expect(bucketLabel({ start: "2026-11-20", end: "2026-11-30" }, "month")).toBe("2026년 11월 20~30일");
    expect(bucketLabel({ start: "2028-02-01", end: "2028-02-29" }, "month")).toBe("2028년 2월");
    // 해를 넘기는 기간 — 일·주에도 연도
    expect(crossesYear({ since: "2026-12-28", until: "2027-01-03" })).toBe(true);
    expect(crossesYear({ since: "2026-12-01", until: "2026-12-31" })).toBe(false);
    expect(bucketLabel({ start: "2026-12-31", end: "2026-12-31" }, "day", true)).toBe("2026. 12. 31.(목)");
    expect(bucketLabel({ start: "2026-12-28", end: "2027-01-03" }, "week", true)).toBe("2026. 12. 28.~2027. 1. 3.");
  });

  it("한국 날짜 오늘·최근 n일·기간 확인", () => {
    expect(kstToday(Date.parse("2026-12-18T15:00:00Z"))).toBe("2026-12-19"); // 한국 자정
    expect(kstToday(Date.parse("2026-12-18T14:59:59Z"))).toBe("2026-12-18");
    expect(lastDays(30, "2026-12-19")).toEqual({ since: "2026-11-20", until: "2026-12-19" });
    expect(daysBetween("2026-01-01", "2027-01-01")).toBe(366);
    expect(periodProblem("2026-01-01", "2027-01-01")).toBeNull();
    expect(periodProblem("2026-01-01", "2027-01-02")).toMatch("366일까지");
    expect(periodProblem("2026-12-02", "2026-12-01")).toMatch("시작일이 끝일보다 늦습니다");
    expect(periodProblem("", "2026-12-01")).toMatch("모두 넣어");
    expect(periodProblem("2026-12", "2026-12-01")).toMatch("꼴로");
  });

  it("막대 높이·작업 문서 합·주소", () => {
    expect(barPercents(report().series)).toEqual([25, 0, 100]);
    expect(barPercents([])).toEqual([]);
    expect(workDocTotal(report())).toBe(6);
    expect(workDocTotal(report({ work_docs: false }))).toBeNull();
    expect(usagePath({})).toBe("/v1/admin/usage");
    expect(usagePath({ since: "2026-12-01", until: "2026-12-19", group: "week", includeTest: true })).toBe(
      "/v1/admin/usage?since=2026-12-01&until=2026-12-19&group=week&include_test=true",
    );
  });
});

describe("등록", () => {
  it("관리자 탭 '사용 실적'(order 20) — 메뉴·경로는 없다, 서버가 끄면 숨는다", () => {
    const reg = buildRegistry([adminFeature, feature]);
    expect(reg.adminTabs.map((t) => [t.id, t.label])).toEqual([
      ["notify", "알림·설정"],
      ["usage", "사용 실적"],
    ]);
    expect(feature.menu).toBeUndefined();
    expect(feature.routes).toBeUndefined();
  });
});

describe("관리자 탭 '사용 실적'", () => {
  beforeEach(() => setSession("c1", "admin", "관리자"));
  afterEach(() => {
    vi.unstubAllGlobals();
    clearSession();
  });

  function openTab(routes: Record<string, unknown> = {}) {
    const reg = buildRegistry([adminFeature, feature]);
    const fetched = mockFetch({ "/healthz": { status: "ok" }, "/v1/admin/usage": report(), ...routes });
    return {
      ...fetched,
      ...renderWithProviders(
        <RegistryProvider registry={reg}>
          <Routes>
            {featureRoutes(reg.routes)}
            <Route path="*" element={<p>다른 화면</p>} />
          </Routes>
        </RegistryProvider>,
        { route: "/admin?tab=usage" },
      ),
    };
  }

  it("요약 숫자·기능별·문서 종류별·기간별 표, 셀 수 없는 칸은 '—' (axe 0)", async () => {
    const { container } = openTab();
    await screen.findByTestId("usage-report");
    expect(screen.getByText(PRIVACY_NOTE)).toBeInTheDocument();
    expect(screen.getByTestId("usage-users")).toHaveTextContent("3");
    expect(screen.getByTestId("usage-users")).toHaveTextContent("직원 2 · 공용 계정 1");
    expect(screen.getByTestId("usage-users")).not.toHaveTextContent("관리자");
    expect(screen.getByTestId("usage-proposals")).toHaveTextContent("4마무리 1");
    expect(screen.getByTestId("usage-docs")).toHaveTextContent("6");
    expect(screen.getByTestId("usage-feedback")).toHaveTextContent("7오류 2 · 건의 5");
    const feats = within(screen.getByTestId("usage-features"));
    expect(feats.getByRole("row", { name: /유사과제 확인/ })).toHaveTextContent("—");
    expect(feats.getByRole("row", { name: /연구계획서/ })).toHaveTextContent("2");
    const docs = within(screen.getByTestId("usage-documents"));
    expect(docs.getByRole("row", { name: /타당성 검토서/ })).toHaveTextContent("1");
    const series = within(screen.getByTestId("usage-series"));
    expect(series.getAllByRole("row")).toHaveLength(4); // 머리 + 3칸
    expect(series.getByRole("row", { name: /12\. 16\.\(수\)/ })).toHaveTextContent("226");
    expect(screen.getAllByTestId("usage-bar")).toHaveLength(3);
    // 날짜 칸이 첫 응답의 기간으로 채워진다
    expect(screen.getByLabelText("시작일")).toHaveValue("2026-12-14");
    expect(screen.getByLabelText("끝일")).toHaveValue("2026-12-16");
    // 세는 법 안내 — 유사과제 확인·기한 관리
    const notes = screen.getByTestId("usage-features-notes");
    for (const n of FEATURE_NOTES) expect(notes).toHaveTextContent(n.text);
    expect(notes).toHaveTextContent("② 실행 횟수가 아닙니다");
    await expectNoA11yViolations(container);
  });

  it("날짜를 바꾸는 동안은 묻지 않고 [조회] 때만 묻는다", async () => {
    const { calls } = openTab();
    await screen.findByTestId("usage-report");
    const asked = () => calls.filter((c) => c.url.startsWith("/v1/admin/usage")).map((c) => c.url);
    expect(asked()).toEqual(["/v1/admin/usage"]);
    const since = screen.getByLabelText("시작일");
    await userEvent.clear(since);
    await userEvent.type(since, "2026-12-01");
    await userEvent.selectOptions(screen.getByLabelText("묶음"), "week");
    await userEvent.click(screen.getByLabelText("시험 계정 포함"));
    expect(asked()).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "조회" }));
    await waitFor(() =>
      expect(asked()).toContain("/v1/admin/usage?since=2026-12-01&until=2026-12-16&group=week&include_test=true"),
    );
  });

  it("틀린 기간은 묻기 전에 알리고, 최근 n일 단추는 바로 묻는다", async () => {
    const { calls } = openTab();
    await screen.findByTestId("usage-report");
    const until = screen.getByLabelText("끝일");
    await userEvent.clear(until);
    await userEvent.type(until, "2026-12-01");
    await userEvent.click(screen.getByRole("button", { name: "조회" }));
    expect(await screen.findByTestId("usage-problem")).toHaveTextContent("시작일이 끝일보다 늦습니다.");
    expect(calls.filter((c) => c.url.startsWith("/v1/admin/usage"))).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "최근 7일" }));
    await waitFor(() => expect(calls.some((c) => c.url.startsWith("/v1/admin/usage?since="))).toBe(true));
    expect(screen.queryByTestId("usage-problem")).toBeNull();
  });

  it("과제 폴더·오류·건의가 꺼져 있으면 그 칸은 빈칸과 안내", async () => {
    const off = report({
      work_docs: false,
      feedback: null,
      documents: KINDS.map(([kind, label], i) => ({ kind, label, count: i === 0 ? 4 : null })),
      series: report().series.map((r) => ({ ...r, documents: null })),
    });
    openTab({ "/v1/admin/usage": off });
    await screen.findByTestId("usage-report");
    expect(screen.getByText(NO_WORK_DOCS)).toBeInTheDocument();
    expect(screen.getByText(NO_FEEDBACK)).toBeInTheDocument();
    expect(screen.getByTestId("usage-docs")).toHaveTextContent("—");
    expect(screen.getByTestId("usage-feedback")).toHaveTextContent("—");
  });

  it("서버 오류는 안내 띠로", async () => {
    openTab({ "/v1/admin/usage": () => problem(422, "기간이 너무 깁니다. 한 번에 366일까지 볼 수 있습니다.") });
    expect(await screen.findByText(/366일까지/)).toBeInTheDocument();
  });
});

describe("관리자 탭 '사용 실적' — 기본 묶음·해 넘김", () => {
  beforeEach(() => setSession("c1", "admin", "관리자"));
  afterEach(() => {
    vi.unstubAllGlobals();
    clearSession();
  });

  it("묶음 칸의 처음 값은 서버 기본 묶음, 해를 넘기면 칸 이름에 연도", async () => {
    const reg = buildRegistry([adminFeature, feature]);
    const weekly = report({
      period: { since: "2026-12-28", until: "2027-01-05", group: "week", days: 9 },
      series: [
        { start: "2026-12-28", end: "2027-01-03", users: 1, proposals: 1, documents: 0 },
        { start: "2027-01-04", end: "2027-01-05", users: 0, proposals: 0, documents: 0 },
      ],
    });
    const { calls } = mockFetch({ "/healthz": { status: "ok" }, "/v1/admin/usage": weekly });
    renderWithProviders(
      <RegistryProvider registry={reg}>
        <Routes>{featureRoutes(reg.routes)}</Routes>
      </RegistryProvider>,
      { route: "/admin?tab=usage" },
    );
    await screen.findByTestId("usage-report");
    expect(screen.getByLabelText("묶음")).toHaveValue("week");
    const series = within(screen.getByTestId("usage-series"));
    expect(series.getByRole("row", { name: /2026\. 12\. 28\.~2027\. 1\. 3\./ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "조회" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("group=week"))).toBe(true));
  });
});
