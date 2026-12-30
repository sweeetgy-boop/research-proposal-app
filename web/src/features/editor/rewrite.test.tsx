/** 고른 문단을 AI 로 고치기(ADR 0134) — 보내는 것, 후보와 차이, [적용]은 넘기기만, 취소·실패, 키보드. 자료는 지어낸 것이다. */
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { DiffText } from "./DiffText";
import RewritePanel, { type RewritePanelProps } from "./RewritePanel";
import type { PassageChange, RewriteOptions, RewriteParagraph, RewriteResult } from "./rewriteApi";

const OPTIONS: RewriteOptions = {
  actions: [
    { key: "shorten", label: "짧게", description: "군더더기를 덜어 냅니다.", instruction: false },
    { key: "custom", label: "직접 입력", description: "어떻게 고칠지 직접 적습니다.", instruction: true },
  ],
  max_paragraphs: 2,
  max_chars: 60,
  max_instruction_chars: 20,
};
const para = (id: string, text: string, extra: Partial<RewriteParagraph> = {}): RewriteParagraph => ({ kind: "paragraph", id, runs: [{ text, bold: false }], ...extra });
const ONE = para("s1:need:0", "점검 체계를 자세히 구축한다.");
const TWO = para("s1:need:1", "현장 두 곳에서 시험한다.");
const CHANGED: PassageChange = {
  id: ONE.id,
  state: "changed",
  before: "점검 체계를 자세히 구축한다.",
  blocks: [{ kind: "paragraph", id: ONE.id, runs: [{ text: "점검 체계", bold: true }, { text: " 구축 예정", bold: false }] }],
  diff: [
    { op: "same", text: "점검 " },
    { op: "del", text: "체계를 자세히 구축한다." },
    { op: "add", text: "체계 구축 예정" },
  ],
  notices: [{ code: "number_lost", level: "warn", message: "원래 글에 있던 수가 없어졌습니다.", items: ["3곳"], spots: [{ before: "현장 3곳에서", after: "" }] }],
  dropped: [{ text: "시간이 50% 줄어든다.", reason: "number", message: "원래 글에 없는 수이거나 단위가 바뀌었습니다." }],
};
const KEPT: PassageChange = { id: TWO.id, state: "kept", before: "현장 두 곳에서 시험한다.", blocks: [TWO], diff: [], notices: [{ code: "not_answered", level: "warn", message: "이 문단은 고친 글을 받지 못했습니다.", items: [], spots: [] }], dropped: [] };
const SECOND: PassageChange = { ...KEPT, state: "changed", blocks: [para(TWO.id, "현장 2곳 시험")], diff: [{ op: "add", text: "현장 2곳 시험" }], notices: [] };
const result = (...changes: PassageChange[]): RewriteResult => ({ cell: "need", action: "shorten", status: "ok", message: "", notes: [], changes });
const URL_ = "/v1/editor/run-1/ai/rewrite";

function show(answer: unknown, over: Partial<RewritePanelProps> = {}) {
  const onApply = vi.fn<RewritePanelProps["onApply"]>();
  const onClose = vi.fn();
  const mock = mockFetch({ "/v1/editor/ai/actions": OPTIONS, [URL_]: answer });
  const passage = { cell: "need", title: "연구 필요성", blocks: [ONE] };
  const view = renderWithProviders(<RewritePanel docRef="run-1" version={3} rev={7} passage={passage} onApply={onApply} onClose={onClose} {...over} />);
  const sent = () => mock.calls.filter((c) => c.url === URL_).map((c) => JSON.parse(String(c.init?.body)));
  return { onApply, onClose, sent, ...view };
}
const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));
async function receive(kind = "짧게") {
  await press(kind);
  await press("고친 글 받기");
  await screen.findByTestId("rewrite-result");
}

it("고른 문단과 종류를 보내고 차이·알림·받아들이지 않은 문장을 보인다", async () => {
  const { sent, container, onApply } = show(result(CHANGED));
  expect(await screen.findByRole("button", { name: "고친 글 받기" })).toBeDisabled();
  await receive();
  expect(sent()).toEqual([{ base_version: 3, base_rev: 7, cell: "need", blocks: [ONE], action: "shorten", instruction: "" }]);
  const box = screen.getByTestId("rewrite-change");
  expect(box.querySelector("del")).toHaveTextContent("체계를 자세히 구축한다.");
  expect(box.querySelector("ins")).toHaveTextContent("체계 구축 예정");
  expect(screen.getByTestId("rewrite-notices")).toHaveTextContent("원래 글에 있던 수가 없어졌습니다. 3곳");
  expect(screen.getByText("받아들이지 않은 문장 1개")).toBeVisible();
  expect(container.querySelector("details")).toBeNull(); // 까닭과 알림을 접어 두지 않는다
  expect(screen.getByTestId("rewrite-dropped")).toHaveTextContent("시간이 50% 줄어든다.");
  await waitFor(() => expect(screen.getByRole("heading", { name: "연구 필요성 — 고친 글" })).toHaveFocus());
  expect(onApply).not.toHaveBeenCalled();
  expect(container.textContent).not.toMatch(/number_lost|not_answered|shorten|gemini|argon/i);
  await expectNoA11yViolations(container);
});

it("알림은 바뀐 자리를 원래 글과 나란히 보이고, 따르지 않은 요청을 한 줄로 말한다", async () => {
  const notes = ["출처를 새로 넣지 않았습니다. 원래 글과 근거 자료에 없는 출처는 지어낼 수 없습니다."];
  const { container } = show({ ...result(CHANGED), notes });
  await receive();
  const spot = screen.getByTestId("rewrite-spot");
  expect(spot).toHaveTextContent("원래 글 “현장 3곳에서”");
  expect(spot).toHaveTextContent("고친 글 없음"); // 빠진 말
  expect(screen.getByRole("list", { name: "요청에 대한 안내" })).toHaveTextContent(notes[0]!);
  await expectNoA11yViolations(container);
});

it("뜻이 바뀐 것과 말만 달라진 것을 나누어 보이고, 옅은 표시도 두 구절을 나란히 보인다", async () => {
  const faint = { code: "ai_decor", level: "faint" as const, message: "원래 글에 없던 꾸밈말이 더해졌습니다.", items: [], spots: [{ before: "점검 체계를", after: "꼼꼼한" }] };
  const { container } = show(result({ ...CHANGED, notices: [...CHANGED.notices, faint] }));
  await receive();
  const warn = screen.getByRole("list", { name: "확인할 것" });
  const light = screen.getByRole("list", { name: "말만 달라진 곳" });
  expect(warn).toHaveTextContent("확인: 원래 글에 있던 수가 없어졌습니다.");
  expect(warn).not.toHaveTextContent("꾸밈말");
  expect(light).toHaveTextContent("원래 글 “점검 체계를”고친 글 “꼼꼼한”");
  expect(light).not.toHaveTextContent("확인:");
  expect(container.textContent).not.toMatch(/faint|warn|decor/);
  await expectNoA11yViolations(container);
});

it("따로 말할 것이 없으면 안내 자리가 없다", async () => {
  show(result(CHANGED));
  await receive();
  expect(screen.queryByTestId("rewrite-notes")).toBeNull();
});

it("나란히 보기는 원래 글과 고친 글을 굵은 글씨까지 보인다", async () => {
  const { container } = show(result(CHANGED));
  await receive();
  await press("나란히 보기");
  expect(screen.getByRole("button", { name: "나란히 보기" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("점검 체계를 자세히 구축한다.")).toBeInTheDocument();
  expect(container.querySelector("strong")).toHaveTextContent("점검 체계");
  await expectNoA11yViolations(container);
});

it("[적용]은 고른 문단만 넘기고, 넘겨받은 쪽이 거절하면 까닭을 보이고 닫지 않는다", async () => {
  const passage = { cell: "need", title: "연구 필요성", blocks: [ONE, TWO] };
  const onApply = vi.fn<RewritePanelProps["onApply"]>().mockReturnValueOnce("그 사이 글이 바뀌었습니다.");
  const { onClose } = show(result(CHANGED, SECOND), { passage, onApply });
  await receive();
  await userEvent.click(screen.getByRole("checkbox", { name: "문단 2 적용" }));
  await press("적용 (1개 문단)");
  expect(onApply).toHaveBeenLastCalledWith("need", [{ sent: ONE, blocks: CHANGED.blocks }]);
  expect(await screen.findByRole("alert")).toHaveTextContent("그 사이 글이 바뀌었습니다.");
  expect(onClose).not.toHaveBeenCalled();
  await press("적용 (1개 문단)");
  await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
});

it("원래 글을 두는 문단은 고를 수 없고 넘기지도 않는다", async () => {
  const passage = { cell: "need", title: "연구 필요성", blocks: [ONE, TWO] };
  const { onApply } = show(result(CHANGED, KEPT), { passage });
  await receive();
  expect(screen.getAllByRole("checkbox")).toHaveLength(1);
  expect(screen.getByText("문단 2 — 원래 글을 그대로 둡니다")).toBeInTheDocument();
  await press("적용");
  expect(onApply.mock.calls[0]![1].map((c) => c.sent.id)).toEqual([ONE.id]);
});

it("직접 입력은 적어야 보낼 수 있고 다른 종류에는 싣지 않는다", async () => {
  const { sent } = show(result(CHANGED));
  await press("직접 입력");
  expect(screen.getByRole("button", { name: "고친 글 받기" })).toBeDisabled();
  const box = screen.getByLabelText("고칠 방법");
  expect(box).toHaveAttribute("maxlength", "20");
  await userEvent.type(box, " 두 문장으로 ");
  await press("고친 글 받기");
  await screen.findByTestId("rewrite-result");
  await receive("짧게");
  expect(sent().map((b) => [b.action, b.instruction])).toEqual([["custom", "두 문장으로"], ["shorten", ""]]);
});

it("[다시]는 같은 요청을 지금 버전으로 다시 보낸다", async () => {
  const { sent } = show(result(CHANGED));
  await receive();
  await press("다시");
  await waitFor(() => expect(sent()).toHaveLength(2));
  expect(sent()[1]).toEqual(sent()[0]);
});

it("보낸 뒤 저장해서 번호가 바뀌었으면 [다시]는 지금 번호로 보내고, 누르는 순간의 문단을 보낸다", async () => {
  const typed = { cell: "need", title: "연구 필요성", blocks: [para(ONE.id, "조합하던 글자까지")] };
  const { sent } = show(result(CHANGED), { settle: async () => typed, currentId: (id) => id.replace("s1:", "s2:") });
  await receive();
  expect(sent()[0].blocks).toEqual(typed.blocks);
  await press("다시");
  await waitFor(() => expect(sent()).toHaveLength(2));
  expect(sent()[1].blocks[0].id).toBe("s2:need:0");
});

it("글 문단이 아니거나 잠긴 것·빈 것은 보내지 않는다", async () => {
  const blocks = [ONE, para("s1:need:9", "앱이 붙인 글", { locked: true }), para("n:1", "  "), { kind: "list", id: "n:2" }];
  const { sent } = show(result(CHANGED), { passage: { cell: "need", title: "연구 필요성", blocks } });
  await receive();
  expect(sent()[0].blocks).toEqual([ONE]);
});

it.each([
  ["문단 수", [ONE, TWO, para("n:1", "셋째")], "한 번에 2개 문단까지 고를 수 있습니다."],
  ["글자 수", [para("n:1", "가".repeat(61))], "고른 글이 너무 깁니다. 한 번에 60자까지입니다."],
])("상한을 넘으면 보내지 않는다 — %s", async (_n, blocks, message) => {
  show(result(CHANGED), { passage: { cell: "need", title: "연구 필요성", blocks } });
  await press("짧게");
  expect(screen.getByRole("alert")).toHaveTextContent(message);
  expect(screen.getByRole("button", { name: "고친 글 받기" })).toBeDisabled();
});

it("고른 문단이 없으면 안내한다", async () => {
  show(result(CHANGED), { passage: null });
  expect(await screen.findByText("고칠 문단에 커서를 두거나 여러 문단을 골라 주십시오.")).toBeInTheDocument();
});

it("기다리는 동안 [취소]하면 요청을 끊고 앞의 후보를 그대로 둔다", async () => {
  let signal: AbortSignal | null | undefined;
  let n = 0;
  show((init?: RequestInit) => {
    n += 1;
    if (n === 1) return result(CHANGED);
    signal = init?.signal;
    return new Promise(() => {});
  });
  await receive();
  await press("다시");
  expect(await screen.findByText(/응답 기다리는 중/)).toBeInTheDocument();
  expect(screen.queryByTestId("rewrite-result")).toBeNull();
  await act(async () => userEvent.click(screen.getByRole("button", { name: "취소" })));
  expect(signal?.aborted).toBe(true);
  expect(screen.getByText(/취소했습니다/)).toBeInTheDocument();
  expect(screen.getByTestId("rewrite-change")).toBeInTheDocument();
});

it("받아들일 글이 없으면 안내만 있고 [적용]이 없다", async () => {
  show({ ...result(KEPT), status: "none", message: "고칠 것이 없습니다. 원래 글을 그대로 둡니다." });
  await receive();
  expect(screen.getByText("고칠 것이 없습니다. 원래 글을 그대로 둡니다.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /적용/ })).toBeNull();
});

it("서버가 거절하면 까닭을 보이고 다시 받을 수 있다", async () => {
  show(problem(409, "다른 화면에서 고쳤습니다. 내 글은 지우지 않았습니다."));
  await press("짧게");
  await press("고친 글 받기");
  expect(await screen.findByText(/다른 화면에서 고쳤습니다/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "고친 글 받기" })).toBeEnabled();
});

it("스위치가 꺼져 있으면 그렇게 알린다", async () => {
  mockFetch({});
  renderWithProviders(<RewritePanel docRef="run-1" version={1} rev={0} passage={null} onApply={vi.fn()} onClose={vi.fn()} />);
  expect(await screen.findByText("지금은 AI 고치기를 쓰지 않습니다.")).toBeInTheDocument();
});

it("키보드만으로 받고 적용한다", async () => {
  const { onApply } = show(result(CHANGED));
  (await screen.findByRole("button", { name: "짧게" })).focus();
  await userEvent.keyboard("{Enter}");
  while (document.activeElement !== screen.getByRole("button", { name: "고친 글 받기" })) await userEvent.tab();
  await userEvent.keyboard("{Enter}");
  await waitFor(() => expect(screen.getByRole("heading", { name: /고친 글$/ })).toHaveFocus());
  while (document.activeElement !== screen.getByRole("button", { name: "적용" })) await userEvent.tab();
  await userEvent.keyboard("{Enter}");
  expect(onApply).toHaveBeenCalledOnce();
});

it("차이의 글은 글자로만 그린다", () => {
  const { container } = renderWithProviders(<DiffText parts={[{ op: "add", text: "<b>굵게</b>" }, { op: "same", text: "\n" }]} />);
  expect(container.querySelector("b")).toBeNull();
  expect(within(container).getByText(/<b>굵게<\/b>/)).toBeInTheDocument();
});
