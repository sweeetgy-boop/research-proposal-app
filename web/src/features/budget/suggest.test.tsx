/** AI 품목·산출근거 제안과 산출근거 도움말(ADR 0119) — [넣기]는 이름·문구만 새 줄에(수량·단가·금액은 빈칸), 사람이 적은
 *  산출근거는 덮지 않는다, 저장 요청 없음, 걸러진 건수, 도움말은 서버가 준 문구 그대로. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as React from "react";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { BudgetConfig, BudgetInput, EstimateResult } from "./api";
import HelpPanel from "./HelpPanel";
import { emptyBudget } from "./model";
import { sectionsFor } from "./sections";
import { applySuggestion, safeLink, suggestState, type BudgetHelp, type SuggestAnswer, type Suggestion } from "./suggestApi";
import SuggestPanel from "./SuggestPanel";

const category = (key: string, input: string, name: string) => ({ key, input, name, group: "", formula_text: "", basis: "", rule: "", unpaid: false, badge: "" });
const CONFIG = {
  max_rows: 3,
  categories: [category("direct_equipment", "equipment", "장비"), category("direct_activity", "activity", "활동비"), category("commissioned", "commissioned", "위탁"), category("indirect", "indirect", "문화")],
  activity_rows: [{ key: "printing", name: "인쇄비" }],
} as unknown as BudgetConfig;

const make = (id: string, cat: string, group: string, name: string, basis: string): Suggestion => ({ id, category: cat, category_name: group, name, basis, evidence: [{ key: "method", title: "연구 방법" }] });
const SENSOR = make("direct_equipment-1", "direct_equipment", "장비", "배수 센서", "상태를 재는 데 필요");
const PRINT = make("printing-1", "printing", "활동비(인쇄비)", "활동비(인쇄비)", "보고서 인쇄");
const TASK = make("commissioned-1", "commissioned", "위탁", "현장 시험", "맡길 일");
const EVENT = make("indirect-1", "indirect", "문화", "소개 자료", "홍보물 제작");
const ANSWER: SuggestAnswer = { suggestions: [SENSOR, PRINT, TASK, EVENT], dropped: { numbers: 2 }, dropped_notices: ["숫자가 들어 있어 뺀 제안 2건"], notice: "", failed: false };

function Host({ start = emptyBudget(), config = CONFIG, readOnly = false, seen }: { start?: BudgetInput; config?: BudgetConfig; readOnly?: boolean; seen?: (v: BudgetInput) => void }) {
  const [input, setInput] = React.useState(start);
  const props = {
    docId: "d-1", version: 1, projectId: null, runId: null, config, input, result: {} as EstimateResult, dirty: false, readOnly,
    onChange: (next: BudgetInput) => {
      seen?.(next);
      setInput(next);
    },
  };
  return (
    <>
      <h1>시험</h1>
      <SuggestPanel {...props} />
      <HelpPanel {...props} />
    </>
  );
}
const URL_AI = "/v1/budget/d-1/ai/suggest";

describe("순수 규칙", () => {
  it("넣은 줄에는 이름과 문구뿐 — 수량·단가·금액 칸을 만들지 않는다", () => {
    let input = emptyBudget();
    for (const s of ANSWER.suggestions) input = applySuggestion(input, CONFIG, s);
    expect(input.equipment).toEqual([{ item: "배수 센서", note: "상태를 재는 데 필요" }]);
    expect(input.commissioned).toEqual([{ task: "현장 시험", note: "맡길 일" }]);
    expect(input.indirect).toEqual([{ item: "소개 자료", basis: "홍보물 제작" }]);
    expect(input.activity).toEqual({ printing: { basis: "보고서 인쇄" } });
    for (const s of ANSWER.suggestions) {
      expect(suggestState(input, CONFIG, s)).toBe("present");
      expect(applySuggestion(input, CONFIG, s)).toBe(input); // 두 번 넣지 않는다
    }
  });

  it("사람이 적은 산출근거를 덮지 않고, 금액만 있는 줄에는 문구만 더한다", () => {
    const typed = { ...emptyBudget(), activity: { printing: { basis: "내가 적은 글", amount: "300" } } };
    expect(suggestState(typed, CONFIG, PRINT)).toBe("taken");
    expect(applySuggestion(typed, CONFIG, PRINT)).toBe(typed);
    const amount = { ...emptyBudget(), activity: { printing: { amount: "300" } } };
    expect(applySuggestion(amount, CONFIG, PRINT).activity.printing).toEqual({ amount: "300", basis: "보고서 인쇄" });
  });

  it("'해당 없음'·줄 수 상한·모르는 비목에는 넣지 않는다", () => {
    expect(suggestState({ ...emptyBudget(), none: ["equipment"] }, CONFIG, SENSOR)).toBe("none");
    expect(suggestState({ ...emptyBudget(), none: ["activity"] }, CONFIG, PRINT)).toBe("none");
    expect(suggestState({ ...emptyBudget(), equipment: [{}, {}, {}] }, CONFIG, SENSOR)).toBe("full");
    expect(suggestState(emptyBudget(), CONFIG, make("x-1", "labor_external", "인건비", "보조", "정리"))).toBe("none");
  });

  it("편집기의 표 아래 자리에 제안 → 도움말 순서로 든다", () => {
    expect(sectionsFor("bottom").map((s) => s.id)).toEqual(["suggest", "help"]);
  });

  it("http·https 만 링크가 된다", () => {
    expect(safeLink("https://example.com/a")).toBe("https://example.com/a");
    expect(safeLink("javascript:alert(1)")).toBe("");
  });
});

describe("AI 제안 화면", () => {
  it("[AI 제안 받기] → 근거·걸러진 건수 → [넣기] 뒤 직접 넣으라는 표시, 저장 요청 없음 — axe 0", async () => {
    const seen: BudgetInput[] = [];
    const { calls } = mockFetch({ [URL_AI]: ANSWER });
    const start = { ...emptyBudget(), activity: { printing: { basis: "내가 적은 글" } } };
    const { container } = renderWithProviders(<Host start={start} seen={(v) => seen.push(v)} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "AI 제안 받기" }));
    const sensor = await screen.findByTestId("suggest-direct_equipment-1");
    expect(sensor).toHaveTextContent("근거: 연구 방법 항목");
    expect(screen.getByTestId("suggest-dropped")).toHaveTextContent("숫자가 들어 있어 뺀 제안 2건");
    const print = screen.getByTestId("suggest-printing-1");
    expect(print).toHaveTextContent("문구만 참고하십시오");
    expect(within(print).queryByRole("button")).toBeNull();
    await user.click(within(sensor).getByRole("button", { name: /넣기/ }));
    expect(seen).toHaveLength(1);
    expect(seen[0]?.equipment).toEqual([{ item: "배수 센서", note: "상태를 재는 데 필요" }]);
    expect(sensor).toHaveTextContent("금액·수량은 직접 넣어 주십시오");
    expect(within(sensor).queryByRole("button")).toBeNull();
    expect(calls.map((c) => c.url)).toEqual([URL_AI]);
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({ budget: start });
    expect(container.textContent).not.toMatch(/gemini|carbon|argon|qwen/i);
    await expectNoA11yViolations(container);
  });

  it("0건·실패 문구를 그대로 보이고, 기다리는 동안 [취소]할 수 있다", async () => {
    let answer: unknown = { ...ANSWER, suggestions: [], dropped_notices: [], notice: "제안할 품목을 찾지 못했습니다 — 직접 적어 주십시오." };
    mockFetch({ [URL_AI]: () => answer });
    renderWithProviders(<Host />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "AI 제안 받기" }));
    expect(await screen.findByText(/찾지 못했습니다/)).toBeInTheDocument();
    answer = problem(409, "제안서 초안이 아직 없습니다.");
    await user.click(screen.getByRole("button", { name: "AI 제안 다시 받기" }));
    expect(await screen.findByText(/초안이 아직 없습니다/)).toBeInTheDocument();
    answer = new Promise(() => {});
    await user.click(screen.getByRole("button", { name: "AI 제안 다시 받기" }));
    await user.click(await screen.findByRole("button", { name: "취소" }));
    await waitFor(() => expect(screen.getByText(/취소했습니다/)).toBeInTheDocument());
  });

  it.each([
    ["볼 수만 있는 문서", <Host key="r" readOnly />],
    ["설정에서 끈 때", <Host key="o" config={{ ...CONFIG, suggest: false }} />],
  ])("%s 에는 제안을 받지 않는다", (_, ui) => {
    renderWithProviders(ui);
    expect(screen.queryByRole("button", { name: /AI 제안/ })).toBeNull();
  });
});

describe("산출근거 도움말", () => {
  const HELP: BudgetHelp = {
    sources: [
      { title: "지어낸 기준", notice_no: "지어낸 고시", effective_label: "시행 2031. 1. 2.", checked_label: "2031-02-03 확인", url: "https://example.com/a" },
      { title: "지어낸 매뉴얼", notice_no: "", effective_label: "시행일 확인 필요", checked_label: "", url: "javascript:alert(1)" },
    ],
    note: "지어낸 안내",
    tips: [{ key: "printing", name: "활동비(인쇄비)", lines: [{ text: "지어낸 요령", article: "" }, { text: "조문이 있는 요령", article: "제0조" }] }],
  };

  it("출처·시행일·안내·요령은 서버가 준 그대로, 조문 번호는 있을 때만", () => {
    renderWithProviders(<Host config={{ ...CONFIG, help: HELP }} />);
    const sources = screen.getByTestId("budget-help-sources");
    expect(sources).toHaveTextContent("참고 기준: 지어낸 기준 (지어낸 고시, 시행 2031. 1. 2. — 2031-02-03 확인)");
    expect(sources).toHaveTextContent("참고 기준: 지어낸 매뉴얼 (시행일 확인 필요)");
    const links = within(sources).getAllByRole("link", { hidden: true });
    expect(links).toHaveLength(1); // http 가 아닌 주소는 링크가 아니다
    expect(links[0]).toHaveAttribute("target", "_blank");
    expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
    const tips = within(screen.getByTestId("help-printing")).getAllByRole("definition", { hidden: true });
    expect(tips.map((t) => t.textContent)).toEqual(["지어낸 요령", "조문이 있는 요령 (제0조)"]);
    expect(screen.getByText("지어낸 안내")).toBeInTheDocument();
  });

  it("설정에 도움말이 없으면 없다고만 보인다", () => {
    renderWithProviders(<Host config={{ ...CONFIG, help: null }} />);
    expect(screen.getByText(/도움말이 준비되지 않았습니다/)).toBeInTheDocument();
  });
});
