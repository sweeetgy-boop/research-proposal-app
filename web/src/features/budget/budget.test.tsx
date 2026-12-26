/** 제안서 "예상 연구비(안)"(ADR 0115) — 순수 규칙, 편집기 화면(치는 동안 저장하지 않고 멈춘 뒤 계산만, 내부인건비 "미지급",
 *  두 금액 나란히, 본문 금액 고르기, 빈칸은 빈칸 그대로, [저장] 한 번·충돌 안내), 과제 폴더 패널. 자료·숫자는 지어낸 것이다. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { keys } from "@/api/hooks";
import { Route, Routes } from "react-router";
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, panelsFor, projectPanelsFor } from "@/app/registry";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { budgetKeys, type BudgetBrief, type BudgetConfig, type BudgetInput, type BudgetView, type EstimateResult, type SaveBody, type Summary } from "./api";
import BudgetDoc from "./BudgetDoc";
import { feature } from "./feature";
import FinalizePanel from "./FinalizePanel";
import { addRow, budgetOf, editorPath, emptyBudget, isDirty, money, problemAt, proposals, removeRow, rowProblems, setActivity, setCell, toggleNone } from "./model";
import ProjectPanel from "./ProjectPanel";
import { sectionsFor, type BudgetSection } from "./sections";

const RUN_ID = "20261201090000-abcd1234";
const DOC_ID = "d-aaaaaaaaaaaa";
const PROJECT: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "시험 배수 개선",
  documents: [{ doc_id: RUN_ID, kind: "proposal", source: "run", title: "시험 배수 개선 연구" }],
};

const CONFIG: BudgetConfig = {
  name: "예상 연구비(안)",
  appendix_name: "연구개발비 산출내역(안)",
  unit: "천원",
  basis_line: "수행기준 제18조 제2항·별표 5 (수행기준 최종 개정 2026. 2. 25.) / 세칙 별지 제3호서식 7. 연구개발비 (세칙 최종 개정 2026. 6. 19.)",
  basis: [],
  checked_on: "2026-12-24",
  indirect_rate_percent: 5,
  max_rows: 30,
  categories: [
    { key: "labor_internal", input: "internal", group: "인건비", name: "내부인건비", formula_text: "대표호봉(월) × 연구기간(개월) × 참여율(%)", basis: "수행기준 별표 5", rule: "지급하지 않는다", unpaid: true, badge: "미지급" },
    { key: "labor_external", input: "external", group: "인건비", name: "외부인건비", formula_text: "대표호봉(월) × 연구기간(개월) × 참여율(%)", basis: "수행기준 별표 5", rule: "", unpaid: false, badge: "" },
    { key: "direct_equipment", input: "equipment", group: "직접비", name: "연구시설·장비·재료비", formula_text: "수량 × 단가(천원)", basis: "수행기준 별표 5", rule: "실 소요경비를 계상", unpaid: false, badge: "" },
    { key: "direct_activity", input: "activity", group: "직접비", name: "연구활동비", formula_text: "구분마다 산출근거와 금액", basis: "수행기준 별표 5", rule: "", unpaid: false, badge: "" },
    { key: "commissioned", input: "commissioned", group: "위탁연구비", name: "위탁연구비", formula_text: "과업마다 총액", basis: "수행기준 별표 5", rule: "", unpaid: false, badge: "" },
    { key: "indirect", input: "indirect", group: "간접비", name: "과학문화활동비", formula_text: "인건비 소계의 5% 이하", basis: "수행기준 별표 5", rule: "", unpaid: false, badge: "" },
  ],
  activity_rows: [
    { key: "domestic_travel", name: "국내여비" },
    { key: "conference", name: "학회참가비" },
    { key: "printing", name: "인쇄비" },
    { key: "advisory", name: "외부전문가자문" },
  ],
  body_bases: [
    { key: "net", label: "실제 소요예산(내부인건비 제외)" },
    { key: "gross", label: "총계(내부인건비 포함)" },
    { key: "none", label: "넣지 않음 — 입력 화면에서 적은 금액 그대로" },
  ],
  unpaid_note: "내부인건비는 계상만 하고 지급하지 않습니다(미지급) — 실제 소요예산에는 들어가지 않습니다.",
};

const BLANK_RESULT: EstimateResult = {
  months: null,
  internal_amounts: [],
  external_amounts: [],
  equipment_amounts: [],
  lines: [],
  net_total: { key: "net_total", title: "실제 소요예산(내부인건비 제외)", amount: null, missing: ["내부인건비를 넣거나 '해당 없음'을 고르십시오"] },
  indirect_cap: null,
  indirect_over: false,
  indirect_rate_percent: 5,
  problems: [],
  warnings: [],
};

function summaryOf(net: number | null, gross: number | null, over = false): Summary {
  const text = (n: number | null) => (n === null ? "—" : `${n.toLocaleString("ko-KR")}천원`);
  return {
    lines: [
      { key: "labor_internal", title: "내부인건비", group: "인건비", kind: "item", amount: gross !== null && net !== null ? gross - net : null, text: text(gross !== null && net !== null ? gross - net : null), missing: net === null ? ["내부인건비를 넣거나 '해당 없음'을 고르십시오"] : [], note: "미지급" },
      { key: "total", title: "총계(내부인건비 포함)", group: "", kind: "total", amount: gross, text: text(gross), missing: gross === null ? ["빈 비목이 있습니다"] : [], note: "" },
    ],
    net: { title: "실제 소요예산(내부인건비 제외)", amount: net, text: text(net), missing: net === null ? ["외부인건비을(를) 넣거나 '해당 없음'을 고르십시오"] : [] },
    gross: { title: "총계(내부인건비 포함)", amount: gross, text: text(gross), missing: gross === null ? ["내부인건비를 넣거나 '해당 없음'을 고르십시오"] : [] },
    indirect_cap: { amount: over ? 1500 : null, text: over ? "1,500천원" : "—", rate_percent: 5, over, label: "과학문화활동비 상한(인건비 소계의 5%)" },
    unpaid_note: CONFIG.unpaid_note,
    warnings: over ? ["과학문화활동비(2,000천원)가 인건비 소계의 5%(1,500천원)를 넘습니다(수행기준 별표 5)."] : [],
    problems: [],
  };
}

function view(over: Partial<BudgetView> = {}): BudgetView {
  return {
    doc_id: DOC_ID,
    version: 1,
    title: "연구개발비 산출내역(안) — 시험 배수 개선 연구",
    name: "예상 연구비(안)",
    appendix_name: "연구개발비 산출내역(안)",
    project_id: PROJECT.id,
    run_id: RUN_ID,
    updated_at: "2026-12-24T00:00:00Z",
    shared: false,
    editable: true,
    input: emptyBudget(),
    result: BLANK_RESULT,
    summary: summaryOf(null, null),
    body_basis: "net",
    account: "",
    attach: true,
    appendix_problem: "",
    body: { basis: "net", basis_label: "실제 소요예산(내부인건비 제외)", wanted: null, wanted_text: "—", current: null, current_text: "—", current_account: "", state: "unknown", message: "실제 소요예산(내부인건비 제외)을 아직 낼 수 없어 본문 금액을 바꾸지 않았습니다." },
    ...over,
  };
}

function renderEditor() {
  return renderWithProviders(<BudgetDoc />, { route: `/budget/${DOC_ID}`, path: "/budget/:docId" });
}

describe("순수 규칙", () => {
  it("빈 칸은 빈 글자 그대로 — 0 으로 바꾸지 않는다", () => {
    const raw = { months: "", equipment: [{ item: "센서", quantity: "3" }], none: ["external", 7], activity: { printing: { basis: "보고서" } }, internal: "깨진 값" };
    const input = budgetOf(raw);
    expect(input.equipment).toEqual([{ item: "센서", quantity: "3" }]);
    expect(input.equipment[0]?.amount).toBeUndefined();
    expect(input.internal).toEqual([]);
    expect(input.none).toEqual(["external"]);
    expect(budgetOf(null)).toEqual(emptyBudget());
    expect(money(null)).toBe("—");
    expect(money(undefined)).toBe("—");
    expect(money(0)).toBe("0천원");
    expect(money(52083)).toBe("52,083천원");
  });

  it("줄 더하기·고치기·지우기·해당 없음은 새 입력을 돌려준다(원래 값은 그대로)", () => {
    const base = emptyBudget();
    const added = addRow(base, "equipment");
    const typed = setCell(added, "equipment", 0, "quantity", "3");
    expect(base.equipment).toEqual([]);
    expect(typed.equipment).toEqual([{ quantity: "3" }]);
    expect(removeRow(typed, "equipment", 0).equipment).toEqual([]);
    expect(setActivity(base, "printing", "amount", "300").activity).toEqual({ printing: { amount: "300" } });
    const none = toggleNone(toggleNone(base, "external", true), "external", true);
    expect(none.none).toEqual(["external"]);
    expect(toggleNone(none, "external", false).none).toEqual([]);
  });

  it("칸·줄에 걸린 계산 문제를 찾는다", () => {
    const problems = [
      { field: "equipment.1.quantity", message: "수량은 숫자로 넣습니다." },
      { field: "equipment.1.amount", message: "금액이 다릅니다." },
      { field: "equipment.10.amount", message: "다른 줄" },
    ];
    expect(problemAt(problems, "equipment.1.quantity")).toBe("수량은 숫자로 넣습니다.");
    expect(problemAt(problems, "equipment.0.quantity")).toBe("");
    expect(rowProblems(problems, "equipment.1")).toEqual(["수량은 숫자로 넣습니다.", "금액이 다릅니다."]);
  });

  it("저장하지 않은 고침 — 입력·본문 금액 기준·예산과목·별첨 가운데 하나라도 다르면", () => {
    const saved = { input: emptyBudget(), body_basis: "net", account: "", attach: true };
    expect(isDirty(saved, { ...saved })).toBe(false);
    expect(isDirty(saved, { ...saved, body_basis: "gross" })).toBe(true);
    expect(isDirty(saved, { ...saved, account: "연구개발비" })).toBe(true);
    expect(isDirty(saved, { ...saved, attach: false })).toBe(true);
    expect(isDirty(saved, { ...saved, input: addRow(emptyBudget(), "internal") })).toBe(true);
    // 서버가 빈 칸을 ""로 채워 돌려줘도, '해당 없음'을 고른 순서가 달라도 고침이 아니다
    const typed = { ...emptyBudget(), equipment: [{ quantity: "3", item: "센서" }], activity: { printing: {} }, none: ["external", "indirect"] };
    const back = { ...emptyBudget(), equipment: [{ kind: "", item: "센서", quantity: "3", amount: "" }], none: ["indirect", "external"] };
    expect(isDirty({ ...saved, input: back }, { ...saved, input: typed })).toBe(false);
    expect(isDirty({ ...saved, input: back }, { ...saved, input: { ...typed, equipment: [{ item: "센서", quantity: "4" }] } })).toBe(true);
  });

  it("과제 폴더 — 제안서가 있을 때만 패널, 잠긴 제안서는 빼고, 문서 종류 이름은 서버 표와 같다", () => {
    const reg = buildRegistry([feature]);
    const panels = (p: ProjectRef) => projectPanelsFor(reg, p, { role: "guest" }).map((x) => x.id);
    expect(panels(PROJECT)).toEqual(["budget"]);
    expect(panels({ id: "p-x", documents: [] })).toEqual([]);
    expect(panels({ id: "p-x", documents: [{ doc_id: RUN_ID, kind: "proposal", source: "run", locked: true }] })).toEqual([]);
    expect(proposals({ id: "p-x", documents: [{ doc_id: "d-1", kind: "research_plan", source: "doc" }] })).toEqual([]);
    expect(feature.docKinds).toEqual([expect.objectContaining({ kind: "budget_estimate", label: "연구개발비 산출내역(안)" })]);
    expect(feature.docKinds?.[0]?.open({ doc_id: DOC_ID, kind: "budget_estimate" })).toBe(editorPath(DOC_ID));
    expect(feature.menu).toBeUndefined(); // 메뉴 자리는 없다 — 과제 폴더에서 연다
  });

  it("다른 기능이 끼우는 자리 — 자리별로, 작은 순서 먼저", () => {
    const lazy = () => Promise.resolve({ default: () => null });
    const list: BudgetSection[] = [
      { id: "help", slot: "bottom", lazy },
      { id: "suggest", slot: "bottom", order: 10, lazy },
      { id: "reference", slot: "top", lazy },
    ];
    expect(sectionsFor("top", list).map((s) => s.id)).toEqual(["reference"]);
    expect(sectionsFor("bottom", list).map((s) => s.id)).toEqual(["suggest", "help"]);
    expect(sectionsFor("top").map((s) => s.id)).toContain("reference"); // 유사과제 연구비 참고 (ADR 0118)
  });
});

describe("편집기 화면", () => {
  it("비목은 설정 순서대로, 내부인건비에 '미지급', 모르는 금액은 '—'(0 이 아니다) — axe 0", async () => {
    mockFetch({ [`/v1/budget/${DOC_ID}`]: { budget: view() }, "/v1/budget/config": { config: CONFIG } });
    const { container } = renderEditor();
    expect(await screen.findByRole("heading", { level: 1, name: "예상 연구비(안)" })).toBeInTheDocument();
    const groups = CONFIG.categories.map((c) => screen.getByTestId(`budget-${c.input}`));
    for (let i = 1; i < groups.length; i += 1) {
      expect(groups[i - 1]!.compareDocumentPosition(groups[i]!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(screen.getByTestId("badge-internal")).toHaveTextContent("미지급");
    expect(screen.queryByTestId("badge-external")).toBeNull();
    expect(screen.getByTestId("budget-basis")).toHaveTextContent("제18조 제2항·별표 5");
    expect(screen.getByTestId("budget-basis")).toHaveTextContent("2026. 2. 25.");
    expect(screen.getByTestId("budget-net")).toHaveTextContent("—");
    expect(screen.getByTestId("budget-gross")).toHaveTextContent("—");
    expect(screen.getByTestId("budget-net")).not.toHaveTextContent("0천원");
    expect(within(screen.getByTestId("budget-total")).getByRole("row", { name: /^내부인건비/ })).toHaveTextContent("미지급");
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled(); // 고친 것이 없다
    // 화면 글에 내부 이름이 없다
    const text = container.textContent ?? "";
    expect(text).not.toMatch(/\brun\b|labor_|net_total|budget_estimate|gross|body_basis/i);
    expect(text).not.toContain(RUN_ID);
    await expectNoA11yViolations(container);
  });

  it("치는 동안 저장하지 않는다 — 멈춘 뒤 계산만 부르고 두 금액을 나란히, [저장] 때 한 번", async () => {
    const computes: BudgetInput[] = [];
    const puts: SaveBody[] = [];
    const computed: EstimateResult = { ...BLANK_RESULT, months: 12, equipment_amounts: [3750] };
    mockFetch({
      [`/v1/budget/${DOC_ID}/compute`]: (init?: RequestInit) => {
        computes.push((JSON.parse(String(init?.body)) as { budget: BudgetInput }).budget);
        return { result: computed, summary: summaryOf(3750, null) };
      },
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body)) as SaveBody;
          puts.push(body);
          return {
            budget: view({
              version: 2,
              input: body.budget,
              result: computed,
              summary: summaryOf(3750, null),
              body_basis: body.body_basis,
              account: body.account,
              attach: body.attach,
              body: { basis: "net", basis_label: "", wanted: 3750, wanted_text: "3,750천원", current: 3750, current_text: "3,750천원", current_account: "연구개발비", state: "matched", message: "본문 소요예산(추정액)에 3,750천원이 들어가 있습니다." },
            }),
            saved: true,
            body_sync: { applied: true, changed: true, message: "", note: "" },
          };
        }
        return { budget: view() };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    const block = await screen.findByTestId("budget-equipment");
    await user.click(within(block).getByRole("button", { name: "연구시설·장비·재료비 줄 더하기" }));
    await user.type(screen.getByLabelText("연구시설·장비·재료비 1 품명"), "진동 센서");
    await user.type(screen.getByLabelText("연구시설·장비·재료비 1 수량"), "3");
    await user.type(screen.getByLabelText("연구시설·장비·재료비 1 단가(천원)"), "1250");
    await user.type(screen.getByLabelText("예산과목"), "연구개발비");
    expect(puts).toHaveLength(0);
    // 멈추면 계산 — 줄 금액과 두 금액(모르는 쪽은 '—')
    await waitFor(() => expect(screen.getByTestId("equipment-amount-0")).toHaveTextContent("3,750천원"));
    expect(computes.at(-1)?.equipment).toEqual([{ item: "진동 센서", quantity: "3", price: "1250" }]);
    expect(computes.length).toBeLessThan(12); // 글자마다 부르지 않는다
    expect(screen.getByTestId("budget-net")).toHaveTextContent("3,750천원");
    expect(screen.getByTestId("budget-gross")).toHaveTextContent("—");
    expect(puts).toHaveLength(0);
    // 본문에 넣을 금액 고르기 — 고른 대로 저장
    const basis = screen.getByTestId("budget-body-basis");
    expect(within(basis).getByRole("radio", { name: /실제 소요예산\(내부인건비 제외\)/ })).toBeChecked();
    await user.click(within(basis).getByRole("radio", { name: /총계\(내부인건비 포함\)/ }));
    await user.click(within(basis).getByRole("radio", { name: /실제 소요예산\(내부인건비 제외\)/ }));
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-saved")).toHaveTextContent("저장했습니다");
    expect(puts).toHaveLength(1);
    expect(puts[0]).toMatchObject({ base_version: 1, body_basis: "net", account: "연구개발비", attach: true });
    // 모르는 칸은 빈 채로 간다 — 0 을 만들어 넣지 않는다
    expect(puts[0]?.budget.equipment).toEqual([{ item: "진동 센서", quantity: "3", price: "1250" }]);
    expect(JSON.stringify(puts[0]?.budget)).not.toContain('"0"');
    expect(screen.getByTestId("budget-body-state")).toHaveTextContent("3,750천원이 들어가 있습니다");
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
  });

  it("본문 금액을 넣지 못한 까닭과 5% 경고를 그대로 보인다", async () => {
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method === "PUT") {
          return {
            budget: view({ version: 2, body_basis: "gross", summary: summaryOf(2000, 32000, true) }),
            saved: true,
            body_sync: { applied: false, changed: false, message: "본문 금액은 아직 넣지 못했습니다 — 제안서 검토가 끝난 뒤 다시 저장해 주십시오.", note: "" },
          };
        }
        return { budget: view({ summary: summaryOf(2000, 32000, true) }) };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    expect(await screen.findByTestId("budget-warnings")).toHaveTextContent("5%");
    expect(screen.getByTestId("indirect-cap")).toHaveTextContent("1,500천원 — 넣은 금액이 상한을 넘습니다");
    expect(screen.getByTestId("budget-net")).toHaveTextContent("2,000천원");
    expect(screen.getByTestId("budget-gross")).toHaveTextContent("32,000천원");
    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: /총계\(내부인건비 포함\)/ }));
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-sync")).toHaveTextContent("검토가 끝난 뒤 다시 저장");
  });

  it.each([
    ["버전만 오른 응답(유사과제 연구비 찾기) — 치던 입력은 그대로, 다음 저장은 새 버전으로", {}, 2],
    ["다른 창에서 예산과목이 바뀌었으면 — 옛 버전으로 저장해 충돌로 멈춘다", { account: "다른 창의 과목" }, 1],
    ["다른 창에서 본문 기준이 바뀌었으면 — 같다", { body_basis: "gross" }, 1],
    ["다른 창에서 별첨 여부가 바뀌었으면 — 같다", { attach: false }, 1],
    ["다른 창에서 표가 바뀌었으면 — 같다", { input: { ...emptyBudget(), months: "7" } }, 1],
  ] as [string, Partial<BudgetView>, number][])("%s", async (_name, other, expected) => {
    const puts: SaveBody[] = [];
    mockFetch({
      [`/v1/budget/${DOC_ID}/ai/reference`]: { budget: view({ version: 2, ...other }), found: true, message: "" },
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view() };
        const body = JSON.parse(String(init.body)) as SaveBody;
        puts.push(body);
        return { budget: view({ version: 3, account: body.account }), saved: true, body_sync: { applied: true, changed: false, message: "", note: "" } };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "연구개발비");
    await user.click(await screen.findByRole("button", { name: "유사과제 연구비 찾아보기" }));
    await waitFor(() => expect(screen.queryByText(/응답 기다리는 중/)).toBeNull());
    if (expected === 1) expect(await screen.findByTestId("budget-newer")).toBeInTheDocument();
    else expect(screen.queryByTestId("budget-newer")).toBeNull();
    expect(screen.getByLabelText("예산과목")).toHaveValue("연구개발비");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ base_version: expected, account: "연구개발비" });
  });

  it("다른 창에서 먼저 저장했으면 안내하고 고친 값을 지우지 않는다", async () => {
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) =>
        init?.method === "PUT" ? problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오.") : { budget: view() },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "연구개발비");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByText(/다른 창에서 먼저 저장했습니다/)).toBeInTheDocument();
    expect(screen.getByLabelText("예산과목")).toHaveValue("연구개발비");
    expect(screen.getByRole("button", { name: "저장" })).toBeEnabled();
  });

  const bodyOf = (state: "matched" | "differs", message: string) => ({ basis: "net" as const, basis_label: "", wanted: 5000, wanted_text: "5,000천원", current: 4000, current_text: "4,000천원", current_account: "", state, message });

  it("본문 금액이 어긋나면 고친 것이 없어도 [저장]할 수 있고, 맞춰지면 다시 꺼진다", async () => {
    const puts: SaveBody[] = [];
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view({ body: bodyOf("differs", "본문 금액이 산출내역과 다릅니다. [저장]하면 산출내역 금액으로 맞춥니다.") }) };
        puts.push(JSON.parse(String(init.body)) as SaveBody);
        const done = puts.length > 1; // 처음에는 넣지 못한다
        return {
          budget: view({ body: done ? bodyOf("matched", "5,000천원이 들어가 있습니다.") : bodyOf("differs", "본문 금액이 산출내역과 다릅니다.") }),
          saved: false,
          body_sync: done
            ? { applied: true, changed: true, message: "본문 소요예산을 4,000천원에서 5,000천원으로 바꿨습니다.", note: "" }
            : { applied: false, changed: false, message: "본문 금액은 아직 넣지 못했습니다 — 끝난 뒤 다시 저장해 주십시오.", note: "" },
        };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    const button = await screen.findByRole("button", { name: "저장" });
    expect(button).toBeEnabled();
    await user.click(button);
    expect(await screen.findByTestId("budget-sync")).toHaveTextContent("끝난 뒤 다시 저장");
    expect(button).toBeEnabled(); // 안내대로 다시 저장할 수 있다
    await user.click(button);
    await waitFor(() => expect(screen.getByTestId("budget-sync")).toHaveTextContent("4,000천원에서 5,000천원으로 바꿨습니다"));
    expect(button).toBeDisabled();
    expect(puts).toHaveLength(2);
  });

  it("저장하는 동안 친 글은 남고 '저장하지 않은 고침'이 된다 — 다음 저장은 새 버전 위에", async () => {
    const puts: SaveBody[] = [];
    let answer: () => void = () => undefined;
    mockFetch({
      [`/v1/budget/${DOC_ID}/compute`]: { result: BLANK_RESULT, summary: summaryOf(null, null) },
      [`/v1/budget/${DOC_ID}`]: async (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view() };
        const body = JSON.parse(String(init.body)) as SaveBody;
        puts.push(body);
        if (puts.length === 1) await new Promise<void>((resolve) => (answer = resolve));
        return { budget: view({ version: body.base_version + 1, input: body.budget, account: body.account }), saved: true, body_sync: { applied: false, changed: false, message: "", note: "" } };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("연구기간(개월)"), "12");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await user.type(screen.getByLabelText("예산과목"), "연구개발비");
    await user.type(screen.getByLabelText("국내여비 산출근거"), "현장 조사");
    answer();
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    expect(screen.getByLabelText("예산과목")).toHaveValue("연구개발비");
    expect(screen.getByLabelText("국내여비 산출근거")).toHaveValue("현장 조사");
    expect(screen.getByText(/저장하지 않은 고침이 있습니다/)).toBeInTheDocument();
    expect(screen.queryByTestId("budget-saved")).toBeNull();
    expect(screen.queryByTestId("budget-newer")).toBeNull(); // 내가 저장한 것이다
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-saved")).toBeInTheDocument();
    expect(puts[1]).toMatchObject({ base_version: 2, account: "연구개발비" });
    expect(puts[1]?.budget.activity.domestic_travel?.basis).toBe("현장 조사");
  });

  // 표가 아닌 칸만 고친 경우 — 표의 고침에 묻어가지 않고 칸마다 따로 센다
  it.each([
    ["예산과목", async (user: ReturnType<typeof userEvent.setup>) => user.type(screen.getByLabelText("예산과목"), "새 과목"), { account: "새 과목" }],
    ["본문에 넣을 금액", async (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByRole("radio", { name: /총계\(내부인건비 포함\)/ })), { body_basis: "gross" }],
    ["별첨으로 붙이기", async (user: ReturnType<typeof userEvent.setup>) => user.click(screen.getByLabelText(/별첨으로 붙이기/)), { attach: false }],
  ])("저장하는 동안 %s만 고쳐도 그 고침이 남는다", async (_name, edit, kept) => {
    const puts: SaveBody[] = [];
    let answer: () => void = () => undefined;
    mockFetch({
      [`/v1/budget/${DOC_ID}/compute`]: { result: BLANK_RESULT, summary: summaryOf(null, null), appendix_problem: "" },
      [`/v1/budget/${DOC_ID}`]: async (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view() };
        const { base_version, budget, ...rest } = JSON.parse(String(init.body)) as SaveBody;
        puts.push({ base_version, budget, ...rest });
        if (puts.length === 1) await new Promise<void>((resolve) => (answer = resolve));
        return { budget: view({ version: base_version + 1, input: budget, ...rest }), saved: true, body_sync: { applied: false, changed: false, message: "", note: "" } };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("연구기간(개월)"), "12");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    await edit(user);
    answer();
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    expect(screen.getByText(/저장하지 않은 고침이 있습니다/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]).toMatchObject({ base_version: 2, ...kept });
  });

  it("409 인데 저장된 입력이 같으면(다른 창에서 찾기만 했다) 다시 저장하라고만 알린다", async () => {
    const puts: SaveBody[] = [];
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view({ version: puts.length ? 2 : 1 }) };
        const body = JSON.parse(String(init.body)) as SaveBody;
        puts.push(body);
        if (body.base_version === 1) return problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오.");
        return { budget: view({ version: 3, account: body.account }), saved: true, body_sync: { applied: false, changed: false, message: "", note: "" } };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "내 과목");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-retry")).toHaveTextContent("다시 저장해 주십시오");
    expect(screen.queryByText(/새로 불러온 뒤/)).toBeNull();
    expect(screen.queryByTestId("budget-newer")).toBeNull();
    expect(screen.getByLabelText("예산과목")).toHaveValue("내 과목");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-saved")).toBeInTheDocument();
    expect(puts.map((p) => [p.base_version, p.account])).toEqual([[1, "내 과목"], [2, "내 과목"]]);
    expect(screen.queryByTestId("budget-retry")).toBeNull();
  });

  it("저장하는 동안 되돌린 고침 — 먼저 도착한 새 버전이 화면 값을 덮지 않는다", async () => {
    let answer: () => void = () => undefined;
    const saved = view({ version: 2, account: "가" });
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: async (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: view() };
        await new Promise<void>((resolve) => (answer = resolve));
        return { budget: saved, saved: true, body_sync: { applied: false, changed: false, message: "", note: "" } };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    const { qc } = renderEditor();
    const user = userEvent.setup();
    const account = await screen.findByLabelText("예산과목");
    await user.type(account, "가");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByRole("button", { name: "저장하는 중…" })).toBeInTheDocument();
    await user.clear(account); // 처음 값(빈칸)으로 되돌렸다
    act(() => qc.setQueryData(budgetKeys.doc(DOC_ID), { budget: saved })); // 저장 응답보다 읽기가 먼저 왔다
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(account).toHaveValue("");
    answer();
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    expect(account).toHaveValue("");
    expect(screen.getByText(/저장하지 않은 고침이 있습니다/)).toBeInTheDocument();
  });

  it("409 가 오면 저장된 새 버전을 스스로 읽어 와 알린다 — 고침을 버리면 그 값이 보인다", async () => {
    let refused = false;
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: refused ? view({ version: 5, account: "다른 창의 과목" }) : view() };
        refused = true;
        return problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오.");
      },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "내 과목");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByTestId("budget-newer")).toBeInTheDocument();
    expect(screen.getByLabelText("예산과목")).toHaveValue("내 과목");
    await user.click(screen.getByRole("button", { name: "고침을 버리고 새로 불러오기" }));
    expect(screen.getByLabelText("예산과목")).toHaveValue("다른 창의 과목");
  });

  it("다시 들어온 화면 — 옛 캐시로 그렸어도 고친 것이 없으면 새 버전으로 바꾼다", async () => {
    let now = view({ version: 2, account: "내가 저장한 과목" });
    const puts: SaveBody[] = [];
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method === "PUT") puts.push(JSON.parse(String(init.body)) as SaveBody);
        return init?.method === "PUT" ? { budget: { ...now, version: 4 }, saved: true, body_sync: { applied: false, changed: false, message: "", note: "" } } : { budget: now };
      },
      "/v1/budget/config": { config: CONFIG },
    });
    const { qc } = renderEditor();
    expect(await screen.findByLabelText("예산과목")).toHaveValue("내가 저장한 과목");
    now = view({ version: 3, account: "다른 창의 과목", input: { ...emptyBudget(), months: "7" } });
    await qc.invalidateQueries({ queryKey: ["budget", "doc", DOC_ID] });
    await waitFor(() => expect(screen.getByLabelText("예산과목")).toHaveValue("다른 창의 과목"));
    expect(screen.getByLabelText("연구기간(개월)")).toHaveValue("7");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("예산과목"), "!");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ base_version: 3, account: "다른 창의 과목!", budget: { months: "7" } });
  });

  it("고친 뒤에 다른 창의 새 버전이 오면 — 화면을 덮지 않고, 저장은 화면을 만든 버전으로 나가 409", async () => {
    let now = view({ version: 2 });
    const puts: SaveBody[] = [];
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { budget: now };
        puts.push(JSON.parse(String(init.body)) as SaveBody);
        return problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오.");
      },
      "/v1/budget/config": { config: CONFIG },
    });
    const { qc } = renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "내 고침");
    now = view({ version: 3, account: "다른 창의 과목" });
    await qc.invalidateQueries({ queryKey: ["budget", "doc", DOC_ID] });
    expect(await screen.findByTestId("budget-newer")).toBeInTheDocument();
    expect(screen.getByLabelText("예산과목")).toHaveValue("내 고침");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]?.base_version).toBe(2); // 새로 읽은 3 이 아니다
    expect(await screen.findByText(/다른 창에서 먼저 저장했습니다\. 새로/)).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /새로 불러오기/ }));
    expect(screen.getByLabelText("예산과목")).toHaveValue("다른 창의 과목");
    expect(screen.queryByTestId("budget-newer")).toBeNull();
    expect(screen.queryByText(/다른 창에서 먼저 저장했습니다/)).toBeNull();
  });

  it("고친 것이 있는 채 [과제 폴더]·[제안서 열기]로 나가면 묻는다", async () => {
    mockFetch({ [`/v1/budget/${DOC_ID}`]: { budget: view() }, "/v1/budget/config": { config: CONFIG } });
    const { container } = renderWithProviders(
      <Routes>
        <Route path="/budget/:docId" element={<BudgetDoc />} />
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>,
      { route: `/budget/${DOC_ID}`, path: "*" },
    );
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("예산과목"), "고침");
    await user.click(screen.getByRole("link", { name: "과제 폴더" }));
    const dialog = await screen.findByRole("dialog", { name: "저장하지 않고 나갈까요?" });
    await expectNoA11yViolations(container);
    await user.click(within(dialog).getByRole("button", { name: "계속 고치기" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByLabelText("예산과목")).toHaveValue("고침");
    await user.click(screen.getByRole("link", { name: "제안서 열기" }));
    await user.click(await screen.findByRole("button", { name: "저장하지 않고 나가기" }));
    expect(await screen.findByText("다른 화면")).toBeInTheDocument();
  });

  it("고친 것이 없으면 묻지 않고 나간다", async () => {
    mockFetch({ [`/v1/budget/${DOC_ID}`]: { budget: view() }, "/v1/budget/config": { config: CONFIG } });
    renderWithProviders(
      <Routes>
        <Route path="/budget/:docId" element={<BudgetDoc />} />
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>,
      { route: `/budget/${DOC_ID}`, path: "*" },
    );
    await userEvent.setup().click(await screen.findByRole("link", { name: "과제 폴더" }));
    expect(await screen.findByText("다른 화면")).toBeInTheDocument();
  });

  /** 받은 사람의 응답 — 주인에게만 뜻 있는 칸은 아예 없다(서버 허용 목록, ADR 0125) */
  const sharedView = () => {
    const gone = ["project_id", "run_id", "body", "body_basis", "account", "attach", "appendix_problem", "reference"];
    const all = Object.entries(view({ shared: true, editable: false }));
    return Object.fromEntries(all.filter(([key]) => !gone.includes(key)));
  };

  it("공유로 열린 문서는 보기만 — 저장 단추가 없고 칸은 잠긴다", async () => {
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: { budget: sharedView() },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    expect(await screen.findByText(/공유받은 문서입니다/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "저장" })).toBeNull();
    expect(screen.getByLabelText("연구기간(개월)")).toBeDisabled();
    expect(screen.queryByLabelText("예산과목")).toBeNull(); // 주인의 제안서에 넣는 값은 오지 않는다
    expect(screen.queryByTestId("budget-body-basis")).toBeNull();
    expect(screen.queryByText("별첨으로 붙이기")).toBeNull();
    expect(screen.getByTestId("budget-net")).toBeInTheDocument();
    expect(screen.queryByText("저장하지 않은 고침이 있습니다", { exact: false })).toBeNull();
    expect(screen.queryByRole("link", { name: "제안서 열기" })).toBeNull();
  });

  it("잠긴 문서는 잠김 안내로", async () => {
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: new Response(JSON.stringify({ type: "about:blank", title: "상태 충돌", status: 409, code: "doc_locked", detail: "이 문서는 지금 버전에서 열 수 없습니다 — 더 새 버전에서 만든 문서입니다. 관리자에게 알려 주십시오." }), {
        status: 409,
        headers: { "content-type": "application/problem+json" },
      }),
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    expect(await screen.findByText(/지금 버전에서 열 수 없습니다/)).toBeInTheDocument();
  });
});

const brief = (over: Partial<BudgetBrief> = {}): BudgetBrief => ({
  doc_id: DOC_ID,
  version: 2,
  title: "연구개발비 산출내역(안) — 시험 배수 개선 연구",
  updated_at: "2026-12-24T00:00:00Z",
  net: { title: "실제 소요예산(내부인건비 제외)", amount: 52083, text: "52,083천원", missing: [] },
  gross: { title: "총계(내부인건비 포함)", amount: 87349, text: "87,349천원", missing: [] },
  body_basis: "net",
  attach: true,
  appendix: { will_attach: true, state: "ready", message: '마무리하면 한글 파일 뒤에 별첨 "연구개발비 산출내역(안)"이 붙습니다.' },
  body: { basis: "net", basis_label: "", wanted: 52083, wanted_text: "52,083천원", current: 40000, current_text: "40,000천원", current_account: "", state: "differs", message: "본문 금액이 산출내역과 다릅니다 — 본문 40,000천원, 산출내역 52,083천원. [저장]하면 산출내역 금액으로 맞춥니다." },
  ...over,
});

describe("과제 폴더 패널", () => {
  it("산출내역이 없으면 [산출내역 쓰기] — 누르면 그 제안서의 문서를 연다", async () => {
    const posts: unknown[] = [];
    mockFetch({
      [`/v1/budget/runs/${RUN_ID}`]: { budget: null },
      "/v1/budget": (init?: RequestInit) => {
        posts.push(JSON.parse(String(init?.body)));
        return { budget: view(), created: true };
      },
    });
    const { container } = renderWithProviders(<ProjectPanel project={PROJECT} />);
    expect(await screen.findByText("아직 산출내역이 없습니다.")).toBeInTheDocument();
    expect(screen.getByText("시험 배수 개선 연구")).toBeInTheDocument();
    await expectNoA11yViolations(container);
    await userEvent.setup().click(screen.getByRole("button", { name: "산출내역 쓰기" }));
    await waitFor(() => expect(posts).toEqual([{ run_id: RUN_ID }]));
    expect(container.textContent).not.toContain(RUN_ID);
  });

  it("산출내역이 잠겨 있으면 잠김 안내 — [산출내역 쓰기]가 없다", async () => {
    mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: null, locked: { doc_id: DOC_ID, title: "연구개발비 산출내역(안)", lock_message: "이 문서는 지금 버전에서 열 수 없습니다." } } });
    renderWithProviders(<ProjectPanel project={PROJECT} />);
    expect(await screen.findByText("이 문서는 지금 버전에서 열 수 없습니다.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "산출내역 쓰기" })).toBeNull();
  });

  it("있으면 두 금액과 본문 금액 상태, [산출내역 열기]", async () => {
    mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: brief() } });
    renderWithProviders(<ProjectPanel project={PROJECT} />);
    expect(await screen.findByTestId("panel-net")).toHaveTextContent("52,083천원");
    expect(screen.getByTestId("panel-gross")).toHaveTextContent("87,349천원");
    expect(screen.getByTestId("panel-body")).toHaveTextContent("본문 금액이 산출내역과 다릅니다");
    expect(screen.getByRole("link", { name: "산출내역 열기" })).toHaveAttribute("href", `/budget/${DOC_ID}`);
  });
});

describe("별첨 표로 만들 수 없는 산출내역", () => {
  it("저장하기 전에 어느 칸인지 알리고, 붙이지 않기로 하면 알리지 않는다", async () => {
    const why = "별첨을 만들 수 없습니다 — '인쇄비 산출근거' 칸을 500자·10줄 안으로 줄여 주십시오.";
    mockFetch({
      [`/v1/budget/${DOC_ID}`]: { budget: view() },
      [`/v1/budget/${DOC_ID}/compute`]: { result: BLANK_RESULT, summary: summaryOf(null, null), appendix_problem: why },
      "/v1/budget/config": { config: CONFIG },
    });
    renderEditor();
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("인쇄비 산출근거"), "긴 글");
    expect(screen.queryByTestId("budget-appendix-problem")).toBeNull();
    expect(await screen.findByTestId("budget-appendix-problem", {}, { timeout: 3000 })).toHaveTextContent(why);
    await user.click(screen.getByLabelText(/별첨으로 붙이기/));
    expect(screen.queryByTestId("budget-appendix-problem")).toBeNull();
  });
});

describe("⑥ 최종 마무리 패널", () => {
  const panel = (status = "final_reviewed") => <FinalizePanel runId={RUN_ID} version={2} status={status} />;

  it("마무리 자리에 걸려 있고, 서버가 끄면 사라진다", () => {
    const registry = buildRegistry([feature]);
    const ids = (features: Record<string, boolean>) => panelsFor(registry, "finalize", { role: "staff", features }).map((p) => p.id);
    expect(ids({ budget: true })).toEqual(["budget-appendix"]);
    expect(ids({ budget: false })).toEqual([]);
  });

  it("두 금액·본문 금액 상태·붙는다는 안내를 보이고, 끄면 그 값만 바로 저장한다", async () => {
    const sent: unknown[] = [];
    const { calls } = mockFetch({
      [`/v1/budget/runs/${RUN_ID}`]: { budget: brief() },
      [`/v1/budget/${DOC_ID}/attach`]: (init?: RequestInit) => {
        sent.push(JSON.parse(String(init?.body)));
        return { budget: brief({ version: 3, attach: false, appendix: { will_attach: false, state: "off", message: "별첨으로 붙이지 않습니다." } }) };
      },
    });
    const { container } = renderWithProviders(panel());
    expect(await screen.findByTestId("finalize-net")).toHaveTextContent("52,083천원");
    expect(screen.getByTestId("finalize-gross")).toHaveTextContent("87,349천원");
    expect(screen.getByTestId("finalize-body")).toHaveTextContent("본문 금액이 산출내역과 다릅니다");
    expect(screen.getByTestId("finalize-appendix")).toHaveTextContent("마무리하면 한글 파일 뒤에 별첨");
    expect(screen.getByRole("link", { name: "산출내역 열기" })).toHaveAttribute("href", `/budget/${DOC_ID}`);
    expect(container.querySelector("form")).toBeNull();
    expect(container.textContent).not.toContain(RUN_ID);
    await expectNoA11yViolations(container);
    const box = screen.getByLabelText(/별첨으로 붙이기/);
    expect(box).toBeChecked();
    await userEvent.setup().click(box);
    await waitFor(() => expect(box).not.toBeChecked());
    expect(sent).toEqual([{ base_version: 2, attach: false }]);
    expect(screen.getByTestId("finalize-appendix")).toHaveTextContent("붙이지 않습니다");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(1);
  });

  it("산출내역이 잠겨 있으면 안내와 '별첨 없이 나갑니다'만 — 새로 쓰는 단추가 없다", async () => {
    const why = "이 문서는 지금 버전에서 열 수 없습니다 — 관리자에게 알려 주십시오.";
    mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: null, locked: { doc_id: DOC_ID, title: "잠긴 산출내역", lock_message: why } } });
    renderWithProviders(panel());
    expect(await screen.findByText(why)).toBeInTheDocument();
    expect(screen.getByText(/마무리하면 별첨 없이 나갑니다/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("저장하는 동안 체크 칸이 잠기고 누른 값을 보이며, 끝나면 편집기 캐시를 버리고 렌더 전 점검을 다시 읽는다", async () => {
    let finish: (v: unknown) => void = () => undefined;
    let checks = 0;
    let cached: () => unknown = () => undefined;
    function Probe() {
      const qc = useQueryClient();
      useQuery({ queryKey: keys.renderCheck(RUN_ID), queryFn: () => ++checks });
      cached = () => qc.getQueryData(["budget", "doc", DOC_ID]);
      return (
        <button type="button" onClick={() => {
            qc.setQueryDefaults(["budget", "doc"], { gcTime: Infinity });
            qc.setQueryData(["budget", "doc", DOC_ID], { budget: view() });
          }}>
          편집기에 다녀옴
        </button>
      );
    }
    mockFetch({
      [`/v1/budget/runs/${RUN_ID}`]: { budget: brief() },
      [`/v1/budget/${DOC_ID}/attach`]: () => new Promise((resolve) => (finish = resolve)),
    });
    renderWithProviders(
      <>
        <Probe />
        {panel()}
      </>,
    );
    const user = userEvent.setup();
    const box = await screen.findByLabelText(/별첨으로 붙이기/);
    await user.click(screen.getByRole("button", { name: "편집기에 다녀옴" }));
    expect(cached()).toBeDefined();
    await waitFor(() => expect(checks).toBe(1));
    await user.click(box);
    await waitFor(() => expect(box).toBeDisabled());
    expect(screen.getByTestId("finalize-appendix")).toHaveTextContent("저장하는 중입니다"); // 끄자마자 내려받지 않게
    expect(box).not.toBeChecked();
    finish({ budget: brief({ version: 3, attach: false, appendix: { will_attach: false, state: "off", message: "별첨으로 붙이지 않습니다." } }) });
    await waitFor(() => expect(box).toBeEnabled());
    expect(box).not.toBeChecked();
    expect(cached()).toBeUndefined();
    await waitFor(() => expect(checks).toBe(2));
  });

  it("본문 금액이 다르면 눈에 띄게, 같으면 보통 글로", async () => {
    for (const [state, strong] of [["differs", true], ["matched", false]] as const) {
      mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: brief({ body: { ...brief().body, state } }) } });
      const { unmount } = renderWithProviders(panel());
      const text = await screen.findByTestId("finalize-body");
      expect(text.classList.contains("text-destructive")).toBe(strong);
      unmount();
    }
  });

  it("바깥이 마무리 양식이어도 체크 칸의 Enter 와 단추가 양식을 내지 않는다", async () => {
    mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: brief() } });
    const submitted = vi.fn((e: React.FormEvent) => e.preventDefault());
    renderWithProviders(
      <form onSubmit={submitted}>
        {panel()}
        <button type="submit">HWPX 내려받기</button>
      </form>,
    );
    (await screen.findByLabelText(/별첨으로 붙이기/)).focus();
    const user = userEvent.setup();
    await user.keyboard("{Enter}");
    expect(submitted).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "HWPX 내려받기" }));
    expect(submitted).toHaveBeenCalledTimes(1);
  });

  it("다른 창에서 먼저 저장했으면 알리고 지금 값을 다시 읽는다", async () => {
    let reads = 0;
    mockFetch({
      [`/v1/budget/runs/${RUN_ID}`]: () => ({ budget: brief({ version: ++reads + 1 }) }),
      [`/v1/budget/${DOC_ID}/attach`]: () => problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 저장해 주십시오."),
    });
    renderWithProviders(panel());
    await userEvent.setup().click(await screen.findByLabelText(/별첨으로 붙이기/));
    expect(await screen.findByText(/다른 창에서 먼저 저장했습니다/)).toBeInTheDocument();
    await waitFor(() => expect(reads).toBe(2));
    expect(screen.getByLabelText(/별첨으로 붙이기/)).toBeChecked();
  });

  it("비었거나 만들 수 없으면 까닭을, 마무리한 뒤에는 다시 내려받으라고 알린다", async () => {
    mockFetch({ [`/v1/budget/runs/${RUN_ID}`]: { budget: brief({ appendix: { will_attach: false, state: "empty", message: "채운 내용이 없어 붙지 않습니다." } }) } });
    renderWithProviders(panel("finalized"));
    const text = await screen.findByTestId("finalize-appendix");
    expect(text).toHaveTextContent("채운 내용이 없어 붙지 않습니다.");
    expect(text).toHaveTextContent("다시 내려받아야 합니다");
  });

  it("산출내역이 없으면 [예상 연구비(안) 쓰기]", async () => {
    const posts: unknown[] = [];
    mockFetch({
      [`/v1/budget/runs/${RUN_ID}`]: { budget: null },
      "/v1/budget": (init?: RequestInit) => {
        posts.push(JSON.parse(String(init?.body)));
        return { budget: view(), created: true };
      },
    });
    renderWithProviders(panel());
    expect(await screen.findByText(/마무리하면 별첨 없이 나갑니다/)).toBeInTheDocument();
    expect(screen.getByText(/제안자 정보는 저장되지 않습니다/)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "예상 연구비(안) 쓰기" }));
    await waitFor(() => expect(posts).toEqual([{ run_id: RUN_ID }]));
  });
});
