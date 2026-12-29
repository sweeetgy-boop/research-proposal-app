/** 연구계획서·평가 기준 자가 점검(ADR 0095) — 과제 폴더 단추, 계획서 화면(선행연구는 앱 칸·서명 칸 빈칸·연도별 목표 안내·
 *  연구개발비 표는 칸을 벗어날 때 계산·[저장] 때만 저장), 자가 점검 화면(참고 점수·확정 칸 없음), 순수 규칙. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, projectActionsFor } from "@/app/registry";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import type { BudgetResult, FormOut, PlanDocOut, SelfEval } from "./api";
import { feature } from "./feature";
import { budgetOf, editableSections, latestPlanId, mergeValues, money, referenceTotal, selfEvalPath, startPath, toggleKey, toKeys } from "./model";
import PlanDoc from "./PlanDoc";

const RUN_ID = "20261201090000-abcd1234";
const PROJECT: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "시험 배수 개선",
  documents: [{ doc_id: RUN_ID, kind: "proposal", source: "run" }],
};
const WITH_PLAN: ProjectRef = {
  ...PROJECT,
  documents: [
    ...(PROJECT.documents ?? []),
    { doc_id: "d-old000000000", kind: "research_plan", source: "doc", updated_at: "2026-12-01" },
    { doc_id: "d-new000000000", kind: "research_plan", source: "doc", updated_at: "2026-12-10" },
  ],
};

const FORM: FormOut = {
  id: "bylaw_annex03",
  name: "연구계획서",
  sections: [
    { key: "project_title", title: "연구과제명", kind: "text", required: true, group: "" },
    { key: "importance_economic", title: "(1) 경제적인 측면", kind: "paragraphs", required: true, group: "1. 연구개발 필요성" },
    { key: "prior_research", title: "선행연구", kind: "table", required: false, group: "1. 연구개발 필요성", columns: [{ key: "content", title: "연구개발 내용" }] },
    { key: "overlap_status", title: "중복성 여부", kind: "choice", required: false, group: "1. 연구개발 필요성" },
    {
      key: "yearly_goals",
      title: "연도별 목표 및 내용",
      kind: "table",
      required: true,
      group: "2. 연구개발 목표 및 내용",
      columns: [
        { key: "year", title: "구분" },
        { key: "goal", title: "연구개발 목표" },
      ],
    },
    { key: "budget_total", title: "총괄표", kind: "table", required: true, group: "7. 연구개발비", columns: [] },
    { key: "submitter_name", title: "제출자 직·성명", kind: "text", required: false, group: "제출" },
    { key: "seal", title: "날인(인)", kind: "blank", required: false, group: "제출" },
  ],
};

const RESULT: BudgetResult = {
  months: 12,
  months_source: "project",
  internal_amounts: [],
  lines: [
    { key: "labor_internal", title: "내부인건비", amount: null, missing: ["내부인건비 줄이 없습니다"] },
    { key: "total", title: "총계", amount: null, missing: [] },
  ],
  indirect_cap: null,
  indirect_over: false,
  single_year: true,
  problems: [],
  warnings: [],
  proposal_budget: "150,000천원",
  year_note: "1차년도(2027년) 기준",
};

function planDoc(over: Partial<PlanDocOut> = {}): PlanDocOut {
  return {
    id: "d-aaaaaaaaaaaa",
    kind: "research_plan",
    kind_label: "연구계획서",
    title: "연구계획서 — 시험 배수 개선 연구",
    version: 1,
    form_id: "bylaw_annex03",
    form_name: "연구계획서",
    project: { id: PROJECT.id, title: "시험 배수 개선" },
    content: {
      values: {
        project_title: "시험 배수 개선",
        importance_economic: ["점검 인력 운용을 효율화한다."],
        prior_research: [{ content: "지어낸 유사 과제 (사내 과제)" }],
        overlap_reason: "유사과제 검색 결과 1건",
        overlap_status: [],
        yearly_goals: [{ year: "1차년도" }],
        submitter_name: "",
        seal: "",
      },
      budget: budgetOf(null),
      budget_result: RESULT,
      plan: {
        proposal_title: "시험 배수 개선 연구",
        proposal_budget: "150,000천원",
        overlap_status: "checked",
        overlap_summary: "",
        overlap_reading: "확인이 필요한 과제 1건 — 제출자가 정해 서명합니다.",
        overlap_rows: [],
        goal_hints: [{ year: "1차년도", draft: "현장 시험으로 점검을 줄인다", hint: "정량 목표 수치를 넣어 주십시오(예: 단위·기준)." }],
        ai: { status: "ok" },
        notices: ["서명하는 칸은 비워 둡니다."],
        drafted: [],
        carried: [],
      },
    },
    updated_at: "2026-12-19T00:00:00Z",
    ...over,
  };
}

const EVAL: SelfEval = {
  plan_title: "시험 배수 개선",
  rows: [
    { key: "title", label: "연구 과제명", points: 10, score: 7, reason: "과제명이 대상을 밝힌다.", basis: ["project_title"], basis_titles: ["연구과제명"], advice: ["더 구체적으로."], empty: false },
    { key: "budget", label: "연구 개발비", points: 10, score: null, reason: "", basis: [], basis_titles: [], advice: ["연구개발비 칸이 비어 있습니다."], empty: true },
  ],
  reference_total: null,
  scored: 1,
  max_total: 100,
  selection_note: "이 화면의 점수는 AI가 낸 참고 점수이며 판정이 아닙니다.",
  ai: { status: "ok" },
  notices: [],
};

describe("순수 규칙", () => {
  it("과제 폴더 단추 — 제안서가 있으면 이어 쓰기, 연구계획서가 있으면 자가 점검(가장 최근)", () => {
    const reg = buildRegistry([feature]);
    const labels = (p: ProjectRef) => projectActionsFor(reg, p, { role: "guest" }).map((a) => a.label);
    expect(labels(PROJECT)).toEqual(["연구계획서로 이어 쓰기"]);
    expect(labels(WITH_PLAN)).toEqual(["연구계획서로 이어 쓰기", "평가 기준으로 자가 점검"]);
    expect(labels({ id: "p-x", documents: [] })).toEqual([]);
    expect(startPath(PROJECT)).toBe(`/plans/new?project=${PROJECT.id}&run=${RUN_ID}`);
    expect(latestPlanId(WITH_PLAN)).toBe("d-new000000000");
    expect(selfEvalPath(WITH_PLAN)).toBe("/plans/d-new000000000/self-eval");
  });

  it("고칠 수 있는 칸에서 서명·앱·연구개발비 칸을 뺀다", () => {
    expect(editableSections(FORM.sections).map((s) => s.key)).toEqual(["project_title", "importance_economic"]);
  });

  it("빈 금액은 0 이 아니라 빈칸", () => {
    expect(money(null)).toBe("빈칸");
    expect(money(0)).toBe("0천원");
    expect(money(47266)).toBe("47,266천원");
    expect(referenceTotal(null, 3)).toContain("점수가 있는 항목 3개");
    expect(referenceTotal(70, 10)).toBe("참고 합계 70점 / 100점");
  });

  it("표 고침은 빈 칸을 뺀 행으로", () => {
    const out = mergeValues({}, FORM.sections, {}, { yearly_goals: [{ year: "1차년도", goal: " " }, { year: "" }] });
    expect(out.yearly_goals).toEqual([{ year: "1차년도" }]);
  });
});

describe("연구계획서 화면", () => {
  it("선행연구는 앱 칸·서명 칸 빈칸 안내·연도별 목표 안내, 칸을 쳐도 [저장] 전에는 저장하지 않는다", async () => {
    const puts: unknown[] = [];
    const budgets: unknown[] = [];
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": (init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body)) as { content: PlanDocOut["content"] };
          puts.push(body);
          return { doc: planDoc({ version: 2, content: body.content }), saved: true };
        }
        return { doc: planDoc() };
      },
      "/v1/forms": { forms: [FORM] },
      "/v1/plans/d-aaaaaaaaaaaa/budget": (init?: RequestInit) => {
        budgets.push(JSON.parse(String(init?.body)));
        return {
          result: {
            ...RESULT,
            internal_amounts: [30000],
            lines: [{ key: "labor_internal", title: "내부인건비", amount: 30000, missing: [] }],
            indirect_cap: 1500,
            indirect_over: true,
            warnings: ["과학문화활동비(2,000천원)가 인건비 소계의 5%(1,500천원)를 넘습니다."],
          },
          values: {},
        };
      },
    });
    const { container } = renderWithProviders(<PlanDoc />, { route: "/plans/d-aaaaaaaaaaaa", path: "/plans/:docId" });
    const overlap = await screen.findByTestId("plan-overlap");
    expect(within(overlap).getByText(/지어낸 유사 과제/)).toBeInTheDocument();
    expect(screen.getByTestId("sign-blank")).toHaveTextContent("서명하는 칸");
    expect(screen.getByTestId("goal-hints")).toHaveTextContent("정량 목표 수치를 넣어 주십시오");
    expect(screen.queryByLabelText("제출자 직·성명")).toBeNull();
    expect(screen.getByTestId("proposal-budget")).toHaveTextContent("총괄표에 넣지 않습니다");
    expect(screen.getByTestId("budget-year-note")).toHaveTextContent("1차년도(2027년) 기준");
    expect(screen.getByLabelText("내부인건비 해당 없음")).not.toBeChecked();

    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "내부인건비 줄 더하기" }));
    const base = screen.getByLabelText("내부인건비 1 대표호봉(월)");
    await user.type(base, "5000");
    await user.type(screen.getByLabelText("내부인건비 1 참여율(%)"), "50");
    expect(puts).toHaveLength(0);
    await user.click(screen.getByLabelText("당해연도 연구기간(개월)")); // 칸을 벗어나면 계산
    await waitFor(() => expect(budgets.length).toBeGreaterThan(0));
    expect(await screen.findByTestId("budget-warnings")).toHaveTextContent("5%");
    expect(screen.getByTestId("internal-amount-0")).toHaveTextContent("30,000천원");
    expect(puts).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    const saved = puts[0] as { content: PlanDocOut["content"] };
    expect(saved.content.budget?.internal[0]).toMatchObject({ base: "5000", rate: "50" });
    await expectNoA11yViolations(container);
  });

  it("[문서 모양으로 고치기]는 저장하지 않은 고침이 없을 때만 — 그 글은 편집 화면으로 넘어가지 않는다", async () => {
    const put = (init?: RequestInit) => ({ doc: planDoc({ version: 2, content: (JSON.parse(String(init!.body)) as { content: PlanDocOut["content"] }).content }), saved: true });
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": (init?: RequestInit) => (init?.method === "PUT" ? put(init) : { doc: planDoc() }),
      "/v1/forms": { forms: [FORM] },
      "/healthz": { status: "ok", features: { editor: true } },
    });
    renderWithProviders(<PlanDoc />, { route: "/plans/d-aaaaaaaaaaaa", path: "/plans/:docId" });
    const user = userEvent.setup();
    expect(await screen.findByTestId("editor-link")).toBeVisible();
    await user.click(await screen.findByRole("button", { name: "내부인건비 줄 더하기" }));
    expect(screen.queryByTestId("editor-link")).toBeNull();
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("editor-link")).toBeVisible();
  });

  it("연구기간 칸 — 과제 날짜로 앱이 채운 칸 표시, 사람이 고칠 수 있다", async () => {
    const form: FormOut = {
      ...FORM,
      sections: [...FORM.sections, { key: "period", title: "연구기간", kind: "text", required: true, group: "6. 연구추진계획" }],
    };
    const base = planDoc();
    const doc = planDoc({
      content: {
        ...base.content,
        values: { ...base.content.values, period: "2027.01.01 ~ 2027.12.31" },
        plan: { ...base.content.plan!, from_project: ["period"] },
      },
    });
    mockFetch({ "/v1/docs/d-aaaaaaaaaaaa": { doc }, "/v1/forms": { forms: [form] } });
    renderWithProviders(<PlanDoc />, { route: "/plans/d-aaaaaaaaaaaa", path: "/plans/:docId" });
    expect(await screen.findByTestId("from-project-period")).toHaveTextContent("앱이 채운 칸");
    const input = screen.getByRole("textbox", { name: "연구기간" });
    expect(input).toHaveAccessibleDescription(/앱이 채운 칸/);
    expect(input).toHaveValue("2027.01.01 ~ 2027.12.31");
    expect(input).not.toHaveAttribute("readonly");
    expect(screen.queryByTestId("from-project-project_title")).toBeNull();
  });

  it("실용화방안 체크 칸 — 저장된 것이 보이고, 바꾼 것만 양식 순서로 [저장] 때 보낸다 (ADR 0123)", async () => {
    const util: FormOut["sections"][number] = {
      key: "utilization_methods",
      title: "실용화방안(해당 항목)",
      kind: "choice",
      required: false,
      group: "5. 활용방안",
      multiple: true,
      options: [
        { key: "software", title: "사. 컴퓨터 프로그램의 개발 및 제공" },
        { key: "manual", title: "아. 매뉴얼 작성 및 배포" },
        { key: "commercialization", title: "차. 실용화계획 있음" },
      ],
    };
    const base = planDoc();
    const doc = planDoc({ content: { ...base.content, values: { ...base.content.values, utilization_methods: ["manual"] } } });
    const puts: { content: PlanDocOut["content"] }[] = [];
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": (init?: RequestInit) => {
        if (init?.method !== "PUT") return { doc };
        const body = JSON.parse(String(init.body)) as { content: PlanDocOut["content"] };
        puts.push(body);
        return { doc: planDoc({ version: 2, content: body.content }), saved: true };
      },
      "/v1/forms": { forms: [{ ...FORM, sections: [...FORM.sections, util] }] },
    });
    const { container } = renderWithProviders(<PlanDoc />, { route: "/plans/d-aaaaaaaaaaaa", path: "/plans/:docId" });
    const cell = await screen.findByTestId("check-utilization_methods");
    expect(within(cell).getByRole("checkbox", { name: /아\. 매뉴얼/ })).toBeChecked();
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
    await userEvent.click(within(cell).getByRole("checkbox", { name: /차\. 실용화계획 있음/ }));
    await userEvent.click(within(cell).getByRole("checkbox", { name: /사\. 컴퓨터/ }));
    await userEvent.click(within(cell).getByRole("checkbox", { name: /아\. 매뉴얼/ }));
    expect(puts).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]!.content.values?.utilization_methods).toEqual(["software", "commercialization"]);
    await expectNoA11yViolations(container);
  });

  it("체크를 켜고 끄기 — 양식에 없는 값은 건드리지 않는다", () => {
    const section = { key: "k", title: "t", kind: "choice" as const, required: false, group: "", options: [{ key: "a", title: "가" }, { key: "b", title: "나" }] };
    expect(toggleKey(section, ["b", "옛값"], "a")).toEqual(["a", "b", "옛값"]);
    expect(toggleKey(section, ["a", "b"], "a")).toEqual(["b"]);
    expect(toKeys("글")).toEqual([]);
  });

  it("자가 점검 — 참고 점수·빈칸·확정 칸 없음", async () => {
    mockFetch({
      "/v1/docs/d-eeeeeeeeeeee": {
        doc: planDoc({ id: "d-eeeeeeeeeeee", kind: "plan_self_eval", form_id: "standard_annex04", content: { eval: EVAL } }),
      },
      "/v1/forms": { forms: [FORM] },
    });
    const { container } = renderWithProviders(<PlanDoc />, { route: "/plans/d-eeeeeeeeeeee", path: "/plans/:docId" });
    const table = await screen.findByTestId("eval-table");
    expect(within(table).getByText("참고 7 / 10")).toBeInTheDocument();
    expect(within(table).getByText("빈칸")).toBeInTheDocument();
    expect(screen.getByTestId("eval-total")).toHaveTextContent("참고 합계 없음");
    expect(screen.getByTestId("eval-blank")).toHaveTextContent("종합 판정 점수·판정·위원 서명·보안등급 칸은 비워 둡니다");
    expect(container.textContent).not.toMatch(/선정입니다|보류입니다/);
    await expectNoA11yViolations(container);
  });
});
