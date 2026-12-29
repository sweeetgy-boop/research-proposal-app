/** 편집 화면 — 칸의 모양·남은 글·충돌 비교·낭독기 이름표·들어가는 단추 (ADR 0133). 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, renderWithProviders, type MockRoute } from "@/test/utils";
import type { Block, SaveBody } from "./api";
import { EditorLink } from "./EditorLink";
import EditorScreen from "./EditorScreen";
import { cellOf, docOf, para, savedAs } from "./testing";

const plan: Block = { kind: "table", id: "t", fixed_rows: false, max_rows: 3, columns: [{ key: "what", title: "내용" }], rows: [{ key: "r0", title: "", cells: { what: "조사" } }] };
const kinds: Block = { kind: "choice", id: "c", multiple: false, options: [{ key: "a", label: "기초" }, { key: "b", label: "응용" }], selected: ["a"] };
const cells = () => [
  cellOf("title", [para("t1", "지어낸 과제")], { title: "과제명", shape: "line", bullet: "" }),
  cellOf("sign", [], { title: "서명", state: "signature", reason: "사람이 직접 쓰는 칸입니다." }),
  cellOf("method", [para("m1", "처음 글")], { title: "방법", required: true }),
  cellOf("plan", [plan], { title: "일정표", shape: "table", allow: { blocks: ["table"], bold: false, max_blocks: 3, max_chars: 100 } }),
  cellOf("kind", [kinds], { title: "과제 유형", shape: "choice", allow: { blocks: ["choice"], bold: false, max_blocks: 1, max_chars: 100 } }),
];
const left = (id: string, text: string) => ({ id, base_version: 2, saved_at: "2026-12-29T10:00:00+09:00", cells: [{ key: "method", title: "방법", text }] });

function open(doc = docOf(cells()), routes: Record<string, MockRoute> = {}) {
  const net = mockFetch({ "/v1/editor/r1/working": () => savedAs(), "/v1/editor/r1/versions": () => savedAs({ version: 4 }), "/v1/editor/r1": () => doc, ...routes });
  const ui = renderWithProviders(<EditorScreen />, { route: "/editor/r1", path: "/editor/:docRef" });
  const sent = (method: string) => net.calls.filter((c) => c.init?.method === method);
  return { ...ui, ...net, sent };
}

it("서식의 칸 순서대로, 고칠 수 없는 칸은 까닭과 함께 — 이름표가 있고 접근성 위반이 없다", async () => {
  const { container } = open();
  const doc = await screen.findByTestId("editor-doc");
  expect(within(doc).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["과제명", "서명", "방법(필수)", "일정표", "과제 유형"]);
  expect(screen.getByText("사람이 직접 쓰는 칸입니다.")).toBeVisible();
  const locked = doc.querySelector('[data-cell="sign"]')!;
  expect(locked.querySelectorAll("[contenteditable=true], input, textarea, button")).toHaveLength(0);
  expect(screen.getByRole("textbox", { name: /방법/ })).toHaveAccessibleDescription(/Enter 로 나눕니다/);
  expect(screen.getByRole("textbox", { name: "일정표 1번째 줄 내용" })).toHaveValue("조사");
  expect(screen.getByRole("radio", { name: "기초" })).toBeChecked();
  expect(screen.getByRole("button", { name: "굵게" })).toBeDisabled();
  await expectNoA11yViolations(container);
});

it("표·선택을 고치고 [저장] — 바뀐 칸만, 실행 취소는 마지막 것부터", async () => {
  const user = userEvent.setup();
  const { sent } = open();
  await user.type(await screen.findByRole("textbox", { name: "일정표 1번째 줄 내용" }), " 끝");
  await user.click(screen.getByRole("button", { name: "일정표 줄 더하기" }));
  await user.click(screen.getByRole("radio", { name: "응용" }));
  await user.click(screen.getByRole("button", { name: "실행 취소" }));
  expect(screen.getByRole("radio", { name: "기초" })).toBeChecked();
  await user.click(screen.getByRole("button", { name: "실행 취소" }));
  expect(screen.queryByRole("textbox", { name: "일정표 2번째 줄 내용" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "저장" }));
  expect((await screen.findAllByText("v4(으)로 저장했습니다."))[0]).toBeVisible();
  const body = JSON.parse(String(sent("POST")[0]!.init!.body)) as SaveBody;
  expect(body.base_version).toBe(3);
  expect(body.cells.map((c) => c.key).sort()).toEqual(["kind", "plan"]);
  expect(JSON.stringify(body.cells)).toContain("조사 끝");
});

it("남은 이전 글은 모두 보이고 하나씩 지운다 — 알 수 없는 알림도 문구는 보인다", async () => {
  const user = userEvent.setup();
  const doc = docOf(cells(), { leftover: [left("l2", "나중 글"), left("l1", "먼저 글")], notices: [{ code: "처음 보는 것", cell: "", block: "", text: "", message: "서버가 전하는 말입니다." }] });
  const { sent } = open(doc, { "/v1/editor/r1/working": () => ({ version: 3, rev: 8 }) });
  const box = await screen.findByTestId("editor-leftover");
  expect(screen.getByText("서버가 전하는 말입니다.")).toBeVisible();
  expect(within(box).getAllByRole("listitem")).toHaveLength(2);
  await user.click(within(box).getAllByRole("button", { name: "지우기" })[1]!);
  await waitFor(() => expect(within(box).getAllByRole("listitem")).toHaveLength(1));
  expect(box).toHaveTextContent("나중 글");
  expect(sent("DELETE").map((c) => c.url)).toEqual(["/v1/editor/r1/working?base_version=3&base_rev=0&what=leftover&id=l1"]);
});

it("충돌 — 내 글은 남고, 비교해서 고른 칸만 최신 글에 얹는다", async () => {
  const user = userEvent.setup();
  const conflict = () => new Response(JSON.stringify({ type: "about:blank", title: "충돌", status: 409, code: "edit_conflict", detail: "다른 화면에서 고쳤습니다.", conflict: { kind: "version", version: 4, rev: 1, base_version: 3, saved_at: "", by: "ai", cells: [{ key: "plan", title: "일정표" }] } }), { status: 409, headers: { "content-type": "application/problem+json" } });
  let now = docOf(cells());
  const { sent } = open(undefined, { "/v1/editor/r1/versions": conflict, "/v1/editor/r1": () => now });
  await user.type(await screen.findByRole("textbox", { name: "일정표 1번째 줄 내용" }), " 내 글");
  await user.click(screen.getByRole("button", { name: "저장" }));
  const alert = await screen.findByTestId("editor-conflict");
  expect(alert).toHaveTextContent("AI가 이 문서를 바꿨습니다");
  expect(alert).toHaveTextContent("일정표");
  expect(screen.getByRole("textbox", { name: "일정표 1번째 줄 내용" })).toHaveValue("조사 내 글");
  now = docOf(cells().map((c) => (c.key === "plan" ? { ...c, blocks: [{ ...plan, rows: [{ key: "r0", title: "", cells: { what: "저장된 글" } }] }] } : c)), { version: 4, rev: 1 });
  await user.click(within(alert).getByRole("button", { name: "비교하고 고르기" }));
  const dialog = await screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
  expect(within(dialog).getByTestId("compare-row")).toHaveTextContent("저장된 글");
  await expectNoA11yViolations(dialog);
  expect(sent("POST")).toHaveLength(1); // 고르기 전에는 아무것도 보내지 않는다
  await user.click(within(dialog).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }));
  await waitFor(() => expect(screen.queryByTestId("editor-conflict")).toBeNull());
  expect(screen.getByRole("textbox", { name: "일정표 1번째 줄 내용" })).toHaveValue("조사 내 글");
});

it("고칠 수 없는 문서는 까닭을 보이고 입력 자리가 없다", async () => {
  open(docOf(cells(), { editable: false, reason: "검토하는 중이라 고칠 수 없습니다." }));
  const doc = await screen.findByTestId("editor-doc");
  expect(screen.getByText("검토하는 중이라 고칠 수 없습니다.")).toBeVisible();
  expect(doc.querySelectorAll("[contenteditable=true], input, textarea")).toHaveLength(0);
  expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
});

describe("[문서 모양으로 고치기]", () => {
  it.each([
    [{ editor: true }, true],
    [{ editor: false }, false],
    [{}, false],
    [undefined, false],
  ])("서버가 켜졌다고 답했을 때만 (%j)", async (features, shown) => {
    const { calls } = mockFetch({ "/healthz": { status: "ok", features } });
    renderWithProviders(<EditorLink docRef="r1" />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    if (shown) expect(await screen.findByRole("link", { name: "문서 모양으로 고치기" })).toHaveAttribute("href", "/editor/r1");
    else {
      await new Promise((r) => setTimeout(r, 20));
      expect(screen.queryByTestId("editor-link")).toBeNull();
    }
  });
});
