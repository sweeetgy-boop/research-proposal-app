/** 유사과제 연구비 참고 패널(ADR 0118) — 누를 때만 찾고, 금액 칸을 채우지 않으며, 저장하지 않은 고침과 버전을 지킨다.
 *  제목·금액은 지어낸 것이다. */
import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, problem } from "@/test/utils";
import { budgetKeys, type BudgetView } from "./api";
import { emptyBudget } from "./model";
import { mergeReference, type ReferenceResult, type ReferenceView } from "./reference";
import ReferencePanel from "./ReferencePanel";
import type { BudgetSectionProps } from "./sections";

const ID = "d-aaaaaaaaaaaa";
const URL = `/v1/budget/${ID}/ai/reference`;
const value = { year: 2024, kind: "사내 과제 목록", budget_text: "", status: "완료", check: false };
const REF: ReferenceView = {
  found_at: "2027-01-02T03:00:00+00:00",
  headline: "유사 과제 3건의 연구비: 최소 10,000 ~ 최대 60,000천원, 중간값 20,000천원",
  stats: { count: 3, min: 10000, max: 60000, median: 20000 },
  notes: ["유사하다고 고른 과제 3건입니다."],
  cautions: ["참고 자료입니다"],
  items: [
    {
      ...value,
      title: "가람 침목 시험",
      amount: 60000,
      amount_text: "60,000천원",
      similar: true,
      similar_label: "유사함",
      others: [{ ...value, title: "가람 침목 시험", kind: "공시 요약문", amount: 59000, amount_text: "59,000천원", budget_text: "59,000천원", year: 2023 }],
    },
    { ...value, title: "나루 신호 시험", amount: null, amount_text: "연구비 값 확인 필요", check: true, similar: false, similar_label: "표에 나온 사내 과제", others: [] },
  ],
};
const budget = (over: Partial<BudgetView> = {}) => ({ doc_id: ID, version: 1, account: "", reference: null, ...over }) as BudgetView;
const result = (over: Partial<ReferenceResult> = {}): ReferenceResult => ({ budget: budget({ version: 2, reference: REF }), based_on: 1, found: true, message: "", ...over });

function show(view: BudgetView, readOnly = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(budgetKeys.doc(ID), { budget: view });
  const onChange = vi.fn();
  const onSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());
  const props = { docId: ID, version: view.version, projectId: null, runId: null, input: emptyBudget(), dirty: true, readOnly, onChange } as unknown as BudgetSectionProps;
  const ui = render(
    <QueryClientProvider client={client}>
      <form onSubmit={onSubmit}>
        <ReferencePanel {...props} />
      </form>
    </QueryClientProvider>,
  );
  const held = () => client.getQueryData<{ budget: BudgetView }>(budgetKeys.doc(ID))!.budget;
  return { ...ui, onChange, onSubmit, held };
}

describe("유사과제 연구비 참고", () => {
  it("누를 때만 찾고 통계·근거 과제·구분·확인 필요를 보인다 — 금액 칸은 채우지 않는다", async () => {
    const { calls } = mockFetch({ [URL]: result() });
    const { container, onChange, onSubmit, held } = show(budget());
    expect(calls).toHaveLength(0);
    await userEvent.setup().click(screen.getByRole("button", { name: "유사과제 연구비 찾아보기" }));
    expect(await screen.findByTestId("reference-headline")).toHaveTextContent("최소 10,000 ~ 최대 60,000천원, 중간값 20,000천원");
    const items = screen.getByTestId("reference-items");
    expect(items).toHaveTextContent("가람 침목 시험");
    expect(within(items).getByText("유사함")).toBeInTheDocument();
    expect(within(items).getByText("표에 나온 사내 과제")).toBeInTheDocument();
    expect(within(items).getByText("연구비 값 확인 필요")).toBeInTheDocument();
    expect(items).toHaveTextContent("적힌 글: 59,000천원");
    expect(screen.getByTestId("reference-cautions")).toHaveTextContent("찾은 날짜");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["다시 찾기"]); // 넣기 단추가 없다
    expect(onChange).not.toHaveBeenCalled();
    expect(onSubmit).not.toHaveBeenCalled();
    expect(held().version).toBe(2);
    await expectNoA11yViolations(container);
  });

  it("3건보다 적으면 서버의 안내만 — 통계를 만들어 보이지 않는다", () => {
    mockFetch({});
    show(budget({ reference: { ...REF, stats: null, headline: "참고할 과제가 3건보다 적어 범위를 내지 않습니다." } }));
    expect(screen.getByTestId("budget-reference")).not.toHaveTextContent("중간값");
    expect(screen.getByRole("button", { name: "다시 찾기" })).toBeInTheDocument();
  });

  it("찾지 못하면 까닭을 보이고 앞서 찾은 결과를 지우지 않는다", async () => {
    mockFetch({ [URL]: result({ found: false, message: "유사과제를 확인하지 못했습니다.", budget: budget() }) });
    show(budget({ reference: REF }));
    await userEvent.setup().click(screen.getByRole("button", { name: "다시 찾기" }));
    expect(await screen.findByTestId("reference-failed")).toHaveTextContent("확인하지 못했습니다");
    expect(screen.getByTestId("reference-headline")).toBeInTheDocument();
  });

  it("오류 응답도 앞서 찾은 결과를 지우지 않는다", async () => {
    mockFetch({ [URL]: problem(409, "다른 창에서 먼저 저장했습니다.") });
    show(budget({ reference: REF }));
    await userEvent.setup().click(screen.getByRole("button", { name: "다시 찾기" }));
    expect(await screen.findByText(/다른 창에서 먼저 저장했습니다/)).toBeInTheDocument();
    expect(screen.getByTestId("reference-headline")).toBeInTheDocument();
  });

  it("기다리는 동안 [취소] — 결과를 바꾸지 않는다", async () => {
    mockFetch({ [URL]: () => new Promise(() => undefined) });
    const { onSubmit, held } = show(budget());
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "유사과제 연구비 찾아보기" }));
    expect(await screen.findByText(/응답 기다리는 중/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "취소" }));
    await waitFor(() => expect(screen.queryByText(/응답 기다리는 중/)).toBeNull());
    expect(onSubmit).not.toHaveBeenCalled(); // 편집기의 저장으로 이어지지 않는다
    expect(held().version).toBe(1);
  });

  it("공유로 열린 문서는 찾아 둔 결과만 본다", () => {
    mockFetch({});
    const first = show(budget(), true);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText("찾아 둔 결과가 없습니다.")).toBeInTheDocument();
    first.unmount();
    show(budget({ reference: REF }), true);
    expect(screen.getByTestId("reference-headline")).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("그 사이 다른 창에서 저장했으면 참고만 얹고 버전은 올리지 않는다(다음 저장이 충돌로 멈춘다)", () => {
    const out = result({ based_on: 3, budget: budget({ version: 4, account: "다른 창", reference: REF }) });
    expect(mergeReference(budget({ version: 1, account: "이 창" }), out)).toMatchObject({ version: 1, account: "이 창", reference: REF });
    expect(mergeReference(budget({ version: 3 }), out)).toMatchObject({ version: 4, account: "다른 창" });
  });
});
