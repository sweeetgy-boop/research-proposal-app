/** ① 입력 화면의 저장이 산출내역이 바꾼 소요예산을 옛 값으로 덮지 않는다(ADR 0115) — 고치지 않은 칸은 저장 직전에 새로 읽은 값.
 *  자료·숫자는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { ProposalRequest } from "@/api/types";
import runFx from "@/test/fixtures/run_drafted.json";
import precheckFx from "@/test/fixtures/precheck.json";
import { mockFetch, problem, renderWithProviders } from "@/test/utils";
import RunIdea from "@/routes/run/RunIdea";
import RunLayout from "@/routes/run/RunLayout";
import RunPrecheck from "@/routes/run/RunPrecheck";
import { mergeBudget, sameBudget } from "./freshBudget";

const id = runFx.run_id;
type RequestBudget = ProposalRequest["budget"];
const OLD = { account: "옛과목", amount_thousand_krw: 5 };
const NEW = { account: "새과목", amount_thousand_krw: 777 };
const REQUEST = { current_state: "궤도 틀림 반복", root_cause: "노반 침하", limitation: "임계치만 봄", goal: "열화 예측", constraints: "", title_hint: "", policy_basis: "", beneficiaries: "", remarks: "", differentiation: "", department: "" };

describe("mergeBudget", () => {
  it.each<[string, RequestBudget, RequestBudget, RequestBudget, RequestBudget]>([
    ["고치지 않았으면 최신 값", OLD, OLD, NEW, NEW],
    ["고치지 않았고 최신이 비었으면 그대로 비움", OLD, OLD, null, null],
    ["없던 칸에 빈 값만 — 고친 것이 아니다", null, { account: "", amount_thousand_krw: null }, NEW, NEW],
    ["공백만 다른 것 — 고친 것이 아니다", { account: "옛 과목", amount_thousand_krw: 5 }, { account: "옛  과목 ", amount_thousand_krw: 5 }, NEW, NEW],
    ["둘 다 고쳤으면 사용자의 값", OLD, { account: "내 과목", amount_thousand_krw: 9 }, NEW, { account: "내 과목", amount_thousand_krw: 9 }],
    ["금액만 고쳤으면 금액만 사용자의 값", OLD, { ...OLD, amount_thousand_krw: 9 }, NEW, { account: "새과목", amount_thousand_krw: 9 }],
    ["예산과목만 지웠으면 지운 대로", OLD, { ...OLD, account: "" }, NEW, { account: "", amount_thousand_krw: 777 }],
    ["금액만 지웠으면 지운 대로", OLD, { ...OLD, amount_thousand_krw: null }, NEW, { account: "새과목", amount_thousand_krw: null }],
  ])("%s", (_name, shown, mine, latest, want) => {
    expect(mergeBudget(shown, mine, latest)).toEqual(want);
  });

  it("0 은 빈칸이 아니다", () => {
    expect(sameBudget({ account: "", amount_thousand_krw: 0 }, null)).toBe(false);
    expect(sameBudget({ account: "", amount_thousand_krw: null }, null)).toBe(true);
  });
});

/** 서버의 저장된 입력(`stored`)을 바꿀 수 있는 가짜 — 미리보기는 진짜처럼 바뀐 칸을 센다 */
function server() {
  const state = { budget: OLD as RequestBudget, failRead: false };
  const labels: Record<string, string> = { department: "제안부서", budget: "소요예산", differentiation: "차별화 방향" };
  const sent: ProposalRequest[] = [];
  const mock = mockFetch({
    [`/v1/runs/${id}`]: runFx,
    [`/v1/runs/${id}/request`]: () =>
      state.failRead ? problem(500, "읽지 못했습니다.") : { run_id: id, request: { ...REQUEST, budget: state.budget }, priority_evidence: [], draft_version: 2, status: "drafted" },
    "/v1/precheck": precheckFx,
    [`/v1/runs/${id}/request/preview`]: (init?: RequestInit) => {
      const req = (JSON.parse(String(init?.body)) as { request: Record<string, unknown> }).request;
      const old: Record<string, unknown> = { ...REQUEST, budget: state.budget };
      const fields = Object.keys(labels).filter((k) => JSON.stringify(req[k]) !== JSON.stringify(old[k]));
      return { run_id: id, version: 2, fields: fields.map((f) => ({ field: f, label: labels[f] })), sections: [], all_sections: 12, can_regenerate: true, reason: null };
    },
    [`/v1/runs/${id}/regenerate`]: (init?: RequestInit) => {
      sent.push((JSON.parse(String(init?.body)) as { request: ProposalRequest }).request);
      return { run_id: id, status: "drafted", mode: "sections", fields: [], regenerated: [], failed: [], kept: [], saved_only: true, version: 2 };
    },
  });
  return { state, sent, ...mock };
}

function open(where: "idea" | "precheck" = "idea") {
  return renderWithProviders(
    <Routes>
      <Route path="/runs/:id" element={<RunLayout />}>
        <Route path="idea" element={<RunIdea />} />
        <Route path="precheck" element={<RunPrecheck />} />
        <Route path="draft" element={<p>초안 화면</p>} />
      </Route>
    </Routes>,
    { route: `/runs/${id}/${where}`, path: "*" },
  );
}

const amount = () => screen.getByLabelText("금액(천원)");
const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));

describe("① 입력 화면", () => {
  it("고치지 않은 화면은 새로 읽은 값으로 바뀐다", async () => {
    const s = server();
    const { qc } = open();
    await waitFor(() => expect(amount()).toHaveValue(5));
    s.state.budget = NEW;
    await qc.invalidateQueries({ queryKey: ["run", id, "inputs"] });
    await waitFor(() => expect(amount()).toHaveValue(777));
    expect(screen.getByLabelText("예산과목")).toHaveValue("새과목");
  });

  it("다른 칸만 고쳤으면 — 고친 글은 두고 소요예산만 새 값, 바뀐 입력에 소요예산이 끼지 않는다", async () => {
    const s = server();
    open();
    await waitFor(() => expect(amount()).toHaveValue(5));
    await userEvent.type(screen.getByLabelText("제안부서"), "지어낸 부서");
    s.state.budget = NEW; // 다른 창에서 산출내역을 저장했다
    await press("입력 저장");
    const dialog = await screen.findByRole("dialog", { name: "바뀐 입력을 초안에 반영할까요?" });
    expect(within(dialog).getByText("제안부서")).toBeInTheDocument();
    expect(within(dialog).queryByText("소요예산")).toBeNull();
    expect(amount()).toHaveValue(777);
    expect(screen.getByLabelText("제안부서")).toHaveValue("지어낸 부서");
    // 창을 띄워 둔 사이에 한 번 더 바뀌어도 최신 값이 간다
    s.state.budget = { account: "새과목", amount_thousand_krw: 888 };
    await press("입력만 저장");
    expect(await screen.findByText("초안 화면")).toBeInTheDocument();
    expect(s.sent).toHaveLength(1);
    expect(s.sent[0]).toMatchObject({ department: "지어낸 부서", budget: { account: "새과목", amount_thousand_krw: 888 } });
  });

  it("이 화면에서 소요예산을 고쳤으면 사용자의 값이 간다", async () => {
    const s = server();
    open();
    await waitFor(() => expect(amount()).toHaveValue(5));
    await userEvent.clear(amount());
    await userEvent.type(amount(), "900");
    await userEvent.clear(screen.getByLabelText("예산과목"));
    await userEvent.type(screen.getByLabelText("예산과목"), "내 과목");
    s.state.budget = NEW;
    await press("입력 저장");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("소요예산")).toBeInTheDocument();
    await press("입력만 저장");
    await waitFor(() => expect(s.sent).toHaveLength(1));
    expect(s.sent[0]?.budget).toEqual({ account: "내 과목", amount_thousand_krw: 900 });
  });

  it("새로 읽지 못하면 저장하지 않고 알린다", async () => {
    const s = server();
    open();
    await waitFor(() => expect(amount()).toHaveValue(5));
    await userEvent.type(screen.getByLabelText("제안부서"), "지어낸 부서");
    s.state.failRead = true;
    await press("입력 저장");
    expect((await screen.findAllByText("읽지 못했습니다."))[0]).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(s.calls.some((c) => c.url.endsWith("/request/preview"))).toBe(false);
  });
});

it("② 유사과제 확인 화면의 저장도 소요예산을 옛 값으로 덮지 않는다", async () => {
  const s = server();
  open("precheck");
  await userEvent.type(await screen.findByLabelText("차별화 방향"), "확장");
  s.state.budget = NEW;
  await press("입력 저장");
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).queryByText("소요예산")).toBeNull();
  await press("입력만 저장");
  await waitFor(() => expect(s.sent).toHaveLength(1));
  expect(s.sent[0]).toMatchObject({ differentiation: "확장", budget: NEW });
});
