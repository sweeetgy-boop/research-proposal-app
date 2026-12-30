/** 편집 화면 — 칸의 모양·남은 글·충돌 비교·낭독기 이름표·들어가는 단추 (ADR 0133). 자료는 모두 지어낸 것이다. */
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { EditorView } from "@tiptap/pm/view";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, renderWithProviders, type MockRoute } from "@/test/utils";
import type { Block, EditDoc, SaveBody } from "./api";
import { EditorLink } from "./EditorLink";
import EditorScreen from "./EditorScreen";
import { drop, keptOf, sending } from "./kept";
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

// jsdom 에는 글자 자리 계산이 없다
beforeAll(() => void Object.assign(Range.prototype, { getClientRects: () => [], getBoundingClientRect: () => new DOMRect() }));
afterEach(() => {
  cleanup(); // 화면이 사라지며 보관한 것까지
  for (const k of keptOf("r1")) drop("r1", k.id);
});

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
  expect(sent("DELETE")).toHaveLength(0); // 한 번 묻는다
  await user.click(within(screen.getByRole("dialog", { name: "이전 글을 지울까요?" })).getByRole("button", { name: "지우기" }));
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
  expect(screen.queryByTestId("editor-mine")).toBeNull(); // 얹은 글은 보관할 까닭이 없다
});

const problem = (status: number, code?: string) => () => new Response(JSON.stringify({ type: "about:blank", title: "오류", status, code, detail: `까닭 ${status}` }), { status, headers: { "content-type": "application/problem+json" } });
const first = { name: "일정표 1번째 줄 내용" };

it("표를 고친 것을 실행 취소하면 되돌린 글도 자동 저장된다", async () => {
  const user = userEvent.setup();
  const { sent } = open();
  await user.type(await screen.findByRole("textbox", first), "!");
  await waitFor(() => expect(sent("PUT")).toHaveLength(1), { timeout: 4000 });
  await user.click(screen.getByRole("button", { name: "실행 취소" }));
  await waitFor(() => expect(sent("PUT")).toHaveLength(2), { timeout: 4000 });
  expect(String(sent("PUT")[1]!.init!.body)).toContain('"what":"조사"');
}, 12_000);

it("되돌리기 — 고치던 글을 먼저 저장하고, 저장하지 못하면 되돌리지 않는다", async () => {
  const user = userEvent.setup();
  let save: MockRoute = problem(503);
  const { sent } = open(undefined, {
    "/v1/editor/r1/versions": () => (save as () => unknown)(),
    "/v1/editor/r1/restore": () => ({ version: 5, rev: 0, saved: true }),
    "/v1/runs/r1/versions": () => ({ versions: [{ version: 2 }, { version: 3 }] }),
  });
  await user.type(await screen.findByRole("textbox", first), "!");
  const back = async () => {
    await user.click(screen.getByRole("button", { name: "이전 버전" }));
    await user.click(await screen.findByRole("button", { name: /^v2/ }));
    await user.click(await screen.findByRole("button", { name: "v2(으)로 되돌리기" }));
  };
  await back();
  expect((await screen.findAllByText(/먼저 저장하지 못해 되돌리지 않았습니다/))[0]).toBeVisible();
  expect(sent("POST").map((c) => c.url)).toEqual(["/v1/editor/r1/versions"]);
  save = () => savedAs({ version: 4 });
  await back();
  await waitFor(() => expect(sent("POST").map((c) => c.url)).toEqual(["/v1/editor/r1/versions", "/v1/editor/r1/versions", "/v1/editor/r1/restore"]));
});

it("비교 — 이 화면에서 고친, 지금 고칠 수 있는 칸만 미리 고른다. 고르지 않은 글은 보관함에 남고 버릴 때는 묻는다", async () => {
  const user = userEvent.setup();
  let now = docOf(cells(), { working: { saved_at: "", cells: ["kind"] } });
  open(undefined, { "/v1/editor/r1/versions": problem(409, "edit_conflict"), "/v1/editor/r1": () => now });
  await user.type(await screen.findByRole("textbox", first), " 내 글");
  await user.click(screen.getByRole("button", { name: "일정표 줄 더하기" }));
  await user.type(screen.getByRole("textbox", { name: "일정표 2번째 줄 내용" }), "둘");
  await user.click(screen.getByRole("button", { name: "저장" }));
  const theirs = (c: ReturnType<typeof cellOf>) => (c.key === "kind" && kinds.kind === "choice" ? { ...c, blocks: [{ ...kinds, selected: ["b"] }] } : c);
  now = docOf(cells().map(theirs), { version: 4 });
  await user.click(within(await screen.findByTestId("editor-conflict")).getByRole("button", { name: "비교하고 고르기" }));
  const dialog = await screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
  expect(within(dialog).getAllByRole("checkbox").map((c) => (c as HTMLInputElement).checked)).toEqual([true, false]);
  expect(within(dialog).getAllByTestId("compare-row")[1]).toHaveTextContent("이전에 자동 저장한 글");
  await user.click(within(dialog).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }));
  const box = await screen.findByTestId("editor-mine");
  expect(box).toHaveTextContent("과제 유형");
  expect(box).not.toHaveTextContent("일정표");
  expect(screen.getByRole("radio", { name: "응용" })).toBeChecked(); // 남의 글을 덮지 않았다
  // 그 칸이 고칠 수 없게 됐으면 고를 자리가 없다
  now = docOf(cells().map(theirs).map((c) => (c.key === "kind" ? { ...c, state: "computed" as const } : c)), { version: 4 });
  await user.click(within(box).getByRole("button", { name: "비교하고 고르기" }));
  const again = await screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
  expect(within(again).queryByRole("checkbox")).toBeNull();
  expect(within(again).getByRole("button", { name: /최신 글에 얹기/ })).toBeDisabled();
  await user.click(within(again).getAllByRole("button", { name: "닫기" })[0]!);
  await user.click(within(box).getByRole("button", { name: "내 글 버리기" }));
  await user.click(screen.getByRole("button", { name: "그대로 두기" }));
  expect(screen.getByTestId("editor-mine")).toBeVisible();
  await user.click(within(box).getByRole("button", { name: "내 글 버리기" }));
  await user.click(within(screen.getByRole("dialog", { name: "보관한 내 글을 버릴까요?" })).getByRole("button", { name: "버리기" }));
  expect(screen.queryByTestId("editor-mine")).toBeNull();
}, 20_000);

it("서버에 닿지 않은 까닭은 우리말로 보인다", async () => {
  const user = userEvent.setup();
  open(undefined, { "/v1/runs/r1/versions": () => { throw new TypeError("Failed to fetch"); } });
  await screen.findByTestId("editor-doc");
  await user.click(screen.getByRole("button", { name: "이전 버전" }));
  expect(await screen.findByText(/서버에 닿지 않았습니다/)).toBeVisible();
  expect(screen.queryByText(/fetch/)).toBeNull();
});

it("비교 — 그 사이 고칠 수 없게 된 칸은 내가 고친 칸이어도 고르지 않고 복사만 권한다", async () => {
  const user = userEvent.setup();
  let now = docOf(cells());
  open(undefined, { "/v1/editor/r1/versions": problem(409, "edit_conflict"), "/v1/editor/r1": () => now });
  await user.type(await screen.findByRole("textbox", first), " 내 글");
  await user.click(screen.getByRole("button", { name: "저장" }));
  now = docOf(cells().map((c) => (c.key === "plan" ? { ...c, state: "computed" as const } : c)), { version: 4 });
  await user.click(within(await screen.findByTestId("editor-conflict")).getByRole("button", { name: "비교하고 고르기" }));
  const dialog = await screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
  expect(within(dialog).queryByRole("checkbox")).toBeNull();
  expect(dialog).toHaveTextContent("복사해 두십시오");
  expect(within(dialog).getByRole("button", { name: "고른 0칸을 최신 글에 얹기" })).toBeDisabled();
});

describe("닿지 않은 글", () => {
  const closing = () => {
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    return e.defaultPrevented;
  };

  it("닿기 전에는 창 닫기를 붙잡고, 닿은 뒤에는 붙잡지 않는다", async () => {
    const user = userEvent.setup();
    open();
    const cell = await screen.findByRole("textbox", first);
    expect(closing()).toBe(false);
    await user.type(cell, "!");
    expect(closing()).toBe(true);
    await waitFor(() => expect(closing()).toBe(false));
  });
  it("떠나면 보관했다가 서버에 닿은 것만 뺀다", async () => {
    const user = userEvent.setup();
    let reply: MockRoute = problem(503);
    const routes = { "/v1/editor/r1/working": () => (reply as () => unknown)() };
    const one = open(undefined, routes);
    await user.type(await screen.findByRole("textbox", first), " 닿지 않은 글");
    one.unmount();
    await waitFor(() => expect(one.sent("PUT")).toHaveLength(1));
    expect(JSON.stringify(keptOf("r1"))).toContain("닿지 않은 글");
    reply = () => savedAs();
    const two = open(undefined, routes);
    await user.type(await screen.findByRole("textbox", first), " 닿은 글");
    two.unmount();
    expect(keptOf("r1")).toHaveLength(2);
    await waitFor(() => expect(keptOf("r1")).toHaveLength(1));
    expect(JSON.stringify(keptOf("r1"))).toContain("닿지 않은 글");
  });
  it("내려놓은 화면은 뒤늦게 보내지 않는다 — 서버가 받지 않은 칸은 보관함으로만 간다", async () => {
    const user = userEvent.setup();
    const { sent } = open(docOf(cells(), { leftover: [left("l1", "먼저 글")] }), { "/v1/editor/r1/working": problem(422, "edit_rejected") });
    await user.type(await screen.findByRole("textbox", first), " 받지 않는 글");
    await waitFor(() => expect(sent("PUT")).toHaveLength(1), { timeout: 4000 });
    await user.click(screen.getByRole("button", { name: "비교하고 가져오기" }));
    await user.click(await screen.findByRole("button", { name: "고른 1칸을 최신 글에 얹기" }));
    expect(await screen.findByTestId("editor-mine")).toHaveTextContent("일정표");
    await new Promise((r) => setTimeout(r, 100));
    expect(sent("PUT")).toHaveLength(1);
  });
  it("문서 밖의 입력 칸이나 다른 창에서 누른 단축키는 가로채지 않는다", async () => {
    open();
    await screen.findByTestId("editor-doc");
    const press = (at: Element) => {
      const e = new KeyboardEvent("keydown", { code: "KeyZ", key: "z", ctrlKey: true, bubbles: true, cancelable: true });
      at.dispatchEvent(e);
      return e.defaultPrevented;
    };
    const outside = document.body.appendChild(document.createElement("input"));
    expect([press(document.body), press(outside)]).toEqual([true, false]);
    outside.remove();
    const dialog = document.body.appendChild(document.createElement("dialog"));
    dialog.setAttribute("open", "");
    expect(press(document.body)).toBe(false);
    dialog.remove();
  });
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

describe("앱이 만드는 칸", () => {
  const cited = (id: string, text: string, mark: string): Block => ({ kind: "paragraph", id, runs: [{ text, bold: false }], mark });
  const made = (version: number, text: string, list: string, mark: string) =>
    docOf([cellOf("body", [cited(`s${version}:body:0`, text, mark)], { title: "국내 연구", bullet: "" }), cellOf("sources", [para("x", list)], { title: "출처 목록", state: "fixed", reason: "앱이 만드는 칸입니다.", bullet: "" })], { kind: "trend_report", version });

  it("새 버전으로 저장하면 보기만 하는 칸과 출처 번호를 다시 읽는다 — 고치던 글은 다시 넣지 않는다", async () => {
    const user = userEvent.setup();
    let now = made(3, "처음 글", "[1] 가 [2] 나", "[2]");
    const { calls } = open(now, { "/v1/editor/r1/versions": () => savedAs({ version: 4, id_map: { "s3:body:0": "s4:body:0" } }), "/v1/editor/r1": () => now });
    const box = await screen.findByRole("textbox", { name: "국내 연구" });
    const line = box.querySelector("p")!;
    expect(line.dataset.mark).toBe("[2]");
    const { view } = (box as unknown as { editor: { view: EditorView } }).editor;
    act(() => view.dispatch(view.state.tr.insertText("덧붙임", 1))); // jsdom 에서는 편집기에 칠 수 없다
    now = made(4, "서버가 가진 글", "[1] 나", "[1]");
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByText("[1] 나")).toBeVisible();
    await waitFor(() => expect(box.querySelector("p")!.dataset.mark).toBe("[1]"));
    expect(box).toBeInTheDocument(); // 같은 편집기 그대로
    expect(box).toHaveTextContent("처음 글");
    expect(box).toHaveTextContent("덧붙임");
    expect(calls.filter((c) => String(c.url).includes("version=4"))).toHaveLength(1);
  });
  it("저장한 뒤 서버에서 그 칸이 보기만 하는 칸이 돼도, 열어 둔 편집기를 빼앗지 않는다", async () => {
    const user = userEvent.setup();
    let now = made(3, "처음 글", "[1] 가", "[1]");
    open(now, { "/v1/editor/r1/versions": () => savedAs({ version: 4, id_map: { "s3:body:0": "s4:body:0" } }), "/v1/editor/r1": () => now });
    const box = await screen.findByRole("textbox", { name: "국내 연구" });
    const { view } = (box as unknown as { editor: { view: EditorView } }).editor;
    act(() => view.dispatch(view.state.tr.insertText("덧붙임", 1)));
    now = { ...made(4, "", "없음", ""), cells: made(4, "", "없음", "").cells.map((c) => ({ ...c, state: "fixed" as const })) };
    await user.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByText("없음")).toBeVisible();
    expect(box).toBeInTheDocument();
    expect(box).toHaveTextContent("덧붙임처음 글");
  });
  it("비워 두면 파일에 대신 나가는 글을 알린다", async () => {
    open(docOf([cellOf("body", [], { title: "국내 연구", empty: "출처가 확인된 문장이 없습니다." })]));
    expect(await screen.findByText("비워 두면 파일에는 이렇게 나갑니다: 출처가 확인된 문장이 없습니다.")).toBeVisible();
  });
  it("자기 화면이 없는 문서는 온 곳으로 돌아간다", async () => {
    mockFetch({ "/v1/editor/r1": () => docOf(cells(), { kind: "report" }) });
    renderWithProviders(<EditorScreen />, { route: { pathname: "/editor/r1", state: { from: "/projects/p-1" } } as never, path: "/editor/:docRef" });
    expect(await screen.findByRole("link", { name: "기존 화면으로" })).toHaveAttribute("href", "/projects/p-1");
  });
});

describe("최신 글로 새로 그리기", () => {
  const box = () => screen.findByRole("textbox", first);
  const planned = (what: string, over = {}) => docOf(cells().map((c) => (c.key === "plan" ? { ...c, blocks: [{ ...plan, rows: [{ key: "r0", title: "", cells: { what } }] } as Block] } : c)), over);
  const versions = { "/v1/runs/r1/versions": () => ({ versions: [{ version: 2 }, { version: 3 }] }) };

  it("견주는 사이 그 칸의 저장된 글이 또 바뀌었으면 얹지 않고 다시 견주게 한다", async () => {
    const user = userEvent.setup();
    let now = docOf(cells());
    open(undefined, { "/v1/editor/r1/versions": problem(409, "edit_conflict"), "/v1/editor/r1": () => now });
    await user.type(await box(), " 내 글");
    await user.click(screen.getByRole("button", { name: "저장" }));
    now = planned("남의 글", { version: 4 });
    await user.click(within(await screen.findByTestId("editor-conflict")).getByRole("button", { name: "비교하고 고르기" }));
    const dialog = () => screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
    expect(await dialog()).toHaveTextContent("남의 글");
    now = planned("또 바뀐 글", { version: 5 });
    await user.click(within(await dialog()).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }));
    await waitFor(async () => expect(await dialog()).toHaveTextContent("또 바뀐 글"));
    expect(document.querySelector('[data-cell="plan"] textarea')).toHaveValue("조사 내 글");
    await user.click(within(await dialog()).getByRole("button", { name: "고른 1칸을 최신 글에 얹기" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await box()).toHaveValue("조사 내 글");
  });
  it("읽은 글이 거듭 옛것이라 입력을 멈추고 읽다가 실패하면, 까닭을 보이고 다시 칠 수 있다", async () => {
    const user = userEvent.setup();
    const old = () => docOf(cells(), { leftover: [left("a", "이전 글")] });
    const answers: MockRoute[] = [];
    let locked: boolean | null = null;
    open(old(), { "/v1/editor/r1": () => ((answers.shift() as (() => unknown) | undefined) ?? old)() });
    await user.type(await box(), "!");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await screen.findByText("모두 저장됨");
    await user.click(within(screen.getByTestId("editor-leftover")).getByRole("button", { name: "비교하고 가져오기" }));
    const dialog = await screen.findByRole("dialog");
    const cell = document.querySelector<HTMLTextAreaElement>('[data-cell="plan"] textarea')!;
    answers.push(old, old, () => {
      locked = cell.readOnly;
      return (problem(503) as () => unknown)();
    });
    await user.click(within(dialog).getByRole("button", { name: /최신 글에 얹기/ }));
    expect((await screen.findAllByText(/까닭 503/))[0]).toBeVisible();
    expect(locked).toBe(true);
    await waitFor(() => expect(cell).not.toHaveAttribute("readonly"));
    expect(cell.isConnected).toBe(true);
  });
  it("버리기로 고른 글은 보내지도 보관하지도 않는다", async () => {
    const user = userEvent.setup();
    const { sent } = open(undefined, { ...versions, "/v1/editor/r1/working": () => ({ version: 3, rev: 9, saved: true }) });
    await user.type(await box(), " 버릴 글");
    await user.click(screen.getByRole("button", { name: "이전 버전" }));
    await user.click(await screen.findByRole("button", { name: "저장하지 않은 고침 버리기" }));
    await user.click(within(await screen.findByRole("dialog", { name: "저장하지 않은 고침을 버릴까요?" })).getByRole("button", { name: "버리기" }));
    await waitFor(async () => expect(await box()).toHaveValue("조사"));
    expect(keptOf("r1")).toEqual([]);
    expect(screen.queryByTestId("editor-mine")).toBeNull();
    expect(sent("PUT")).toEqual([]);
  });
  it("버린 뒤 새 글을 읽는 데 오래 걸려도 버린 글을 보내지 않는다", async () => {
    const user = userEvent.setup();
    let gone = false;
    const slow = () => new Promise((done) => setTimeout(() => done(new Response(JSON.stringify(docOf(cells(), { rev: 9 })), { headers: { "content-type": "application/json" } })), 2_000));
    const { sent } = open(undefined, {
      ...versions,
      "/v1/editor/r1/working": () => ((gone = true), { version: 3, rev: 9, saved: true }),
      "/v1/editor/r1": () => (gone ? slow() : docOf(cells())) as unknown,
    });
    await user.type(await box(), " 버릴 글");
    await user.click(screen.getByRole("button", { name: "이전 버전" }));
    await user.click(await screen.findByRole("button", { name: "저장하지 않은 고침 버리기" }));
    await user.click(within(await screen.findByRole("dialog", { name: "저장하지 않은 고침을 버릴까요?" })).getByRole("button", { name: "버리기" }));
    await waitFor(async () => expect(await box()).toHaveValue("조사"), { timeout: 4_000 });
    expect(sent("DELETE")).toHaveLength(1);
    expect(sent("PUT")).toEqual([]);
  }, 10_000);

  describe("앞 화면의 저장이 뒤늦게 닿으면", () => {
    const real = window.setTimeout;
    beforeEach(() => void vi.spyOn(window, "setTimeout").mockImplementation(((f: () => void, ms?: number) => real(f, ms === 15_000 ? 0 : ms)) as typeof window.setTimeout));
    afterEach(() => void vi.restoreAllMocks());
    const late = () => {
      let arrive!: () => void;
      sending("r1", new Promise<void>((done) => (arrive = done)));
      return arrive;
    };
    it("서버의 글이 그대로면 아무것도 다시 그리지 않는다", async () => {
      const arrive = late();
      const { calls } = open();
      const before = await box();
      const read = () => calls.filter((c) => /\/r1$/.test(String(c.url))).length;
      const was = read();
      arrive();
      await waitFor(() => expect(read()).toBe(was + 1));
      await act(() => new Promise((r) => setTimeout(r, 30)));
      expect(read()).toBe(was + 1);
      expect(await box()).toBe(before);
    });
    it("조합하는 동안에는 다시 그리지 않고, 끝나면 고친 칸을 얹어 그린다", async () => {
      const arrive = late();
      let now = docOf(cells());
      open(undefined, { "/v1/editor/r1": () => now });
      const user = userEvent.setup();
      const before = await box();
      await user.type(before, " 내 글");
      fireEvent.compositionStart(before);
      now = docOf(cells().map((c) => (c.key === "title" ? { ...c, blocks: [para("t1", "늦게 닿은 과제명")] } : c)), { rev: 1 });
      arrive();
      await act(() => new Promise((r) => setTimeout(r, 200)));
      expect(await box()).toBe(before);
      expect(before).not.toHaveAttribute("readonly");
      expect(screen.getByRole("textbox", { name: /^과제명/ })).toHaveTextContent("지어낸 과제");
      expect(document.querySelector('[data-cell="title"] [contenteditable="true"]')).toBeNull(); // 옛 글은 고칠 수 없다
      fireEvent.compositionEnd(before);
      await waitFor(() => expect(screen.getByRole("textbox", { name: /^과제명/ })).toHaveTextContent("늦게 닿은 과제명"));
      expect(await box()).not.toBe(before);
      expect(await box()).toHaveValue("조사 내 글");
      expect(await box()).toHaveFocus();
      expect(screen.queryByTestId("editor-conflict")).toBeNull();
      expect(screen.queryByTestId("editor-mine")).toBeNull();
    });
    it("새 글을 읽는 사이 조합이 시작돼도 그 조합이 끝날 때까지 그리지 않는다", async () => {
      const arrive = late();
      const now = docOf(cells().map((c) => (c.key === "title" ? { ...c, blocks: [para("t1", "늦게 닿은 과제명")] } : c)), { rev: 1 });
      let reads = 0;
      let answer!: () => void;
      const slow = new Promise<void>((done) => (answer = done));
      const reply = (doc: unknown) => new Response(JSON.stringify(doc), { headers: { "content-type": "application/json" } });
      open(undefined, { "/v1/editor/r1": () => (++reads === 1 ? docOf(cells()) : reads === 2 ? now : slow.then(() => reply(now))) as unknown });
      const before = await box();
      act(() => before.focus());
      arrive();
      await waitFor(() => expect(reads).toBe(3));
      fireEvent.compositionStart(before);
      answer();
      await act(() => new Promise((r) => setTimeout(r, 150)));
      expect(await box()).toBe(before);
      fireEvent.compositionEnd(before);
      await waitFor(() => expect(screen.getByRole("textbox", { name: /^과제명/ })).toHaveTextContent("늦게 닿은 과제명"));
      expect(await box()).toHaveFocus();
    });
    const reply = (doc: unknown) => new Response(JSON.stringify(doc), { headers: { "content-type": "application/json" } });
    const title = () => screen.getByRole("textbox", { name: /^과제명/ });
    const arrived = (what: string, rev: number) => docOf(planned(what).cells.map((c) => (c.key === "title" ? { ...c, blocks: [para("t1", "늦게 닿은 과제명")] } : c)), { rev });
    /** 잇는 동안 이 화면의 자동 저장이 한 번 간 뒤의 서버 글은 `after` */
    const whileSaving = async (after: EditDoc) => {
      const user = userEvent.setup();
      const arrive = late();
      let reads = 0;
      let saved!: () => void;
      const put = new Promise<void>((done) => (saved = done));
      open(undefined, {
        "/v1/editor/r1/working": () => (setTimeout(saved, 50), savedAs({ rev: 2 })),
        "/v1/editor/r1": () => (++reads === 1 ? docOf(cells()) : reads === 2 ? arrived("조사", 1) : put.then(() => reply(after))) as unknown,
      });
      const before = await box();
      await user.type(before, " 두  칸");
      arrive();
      await waitFor(() => expect(reads).toBe(3));
      await act(() => put);
      return { user, before };
    };
    it("서버가 다듬어 저장한 내 글은 남이 바꾼 글이 아니다 — 묻지 않고 잇는다", async () => {
      const { before } = await whileSaving(arrived("조사 두 칸", 2));
      await waitFor(() => expect(title()).toHaveTextContent("늦게 닿은 과제명"));
      expect(await box()).not.toBe(before);
      expect(await box()).toHaveValue("조사 두  칸");
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(screen.queryByTestId("editor-conflict")).toBeNull();
    }, 10_000);
    it("고치던 칸이 정말 바뀌었으면 까닭을 보이고, 비교 창을 닫아도 '저장됨'이 되지 않는다", async () => {
      const { user } = await whileSaving(arrived("남이 고친 글", 7));
      const dialog = await screen.findByRole("dialog", { name: "내 글과 저장된 글 비교" });
      await user.click(within(dialog).getAllByRole("button", { name: "닫기" })[0]!);
      const alert = screen.getByTestId("editor-conflict");
      expect(alert).toHaveTextContent("그 사이 이 문서가 바뀌었습니다");
      expect(screen.getByTestId("editor-status")).toHaveTextContent("저장을 멈췄습니다");
      expect(await box()).toHaveValue("조사 두  칸");
      await user.click(within(alert).getByRole("button", { name: "최신 글 열기" }));
      await waitFor(async () => expect(await box()).toHaveValue("남이 고친 글"));
      expect(document.querySelector('[data-cell="title"] [contenteditable="true"]')).not.toBeNull(); // 잠긴 칸이 남지 않는다
      expect(screen.getByTestId("editor-mine")).toHaveTextContent("일정표"); // 내 글은 보관해 두었다
    }, 10_000);
    it.each([2, 3])("이으려는 %i번째 읽기가 끊겨도 다시 읽어 잇는다", async (broken) => {
      const arrive = late();
      let reads = 0;
      open(undefined, { "/v1/editor/r1": () => (++reads === broken ? (problem(503) as () => unknown)() : reads === 1 ? docOf(cells()) : arrived("조사", 1)) });
      await box();
      arrive();
      await waitFor(() => expect(title()).toHaveTextContent("늦게 닿은 과제명"), { timeout: 4_000 });
    }, 10_000);
    it.each([2, 3])("이으려는 %i번째 읽기에서 문서가 없어졌으면(404) 그만 읽고 화면의 글을 둔다", async (gone) => {
      const arrive = late();
      let reads = 0;
      open(undefined, { "/v1/editor/r1": () => (++reads >= gone ? (problem(404) as () => unknown)() : reads === 1 ? docOf(cells()) : arrived("조사", 1)) });
      const before = await box();
      arrive();
      await waitFor(() => expect(reads).toBe(gone));
      await act(() => new Promise((r) => setTimeout(r, 900))); // 다시 읽는 틈(0.5초)보다 길게
      expect(reads).toBe(gone);
      expect(await box()).toBe(before);
    }, 10_000);
    it("조합하는 사이 화면을 떠났으면 그리지 않는다", async () => {
      const arrive = late();
      let now = docOf(cells());
      const { calls, unmount } = open(undefined, { "/v1/editor/r1": () => now });
      fireEvent.compositionStart(await box());
      now = docOf(cells(), { rev: 1 });
      arrive();
      await act(() => new Promise((r) => setTimeout(r, 50)));
      const was = calls.length;
      fireEvent.compositionEnd(await box());
      unmount();
      await act(() => new Promise((r) => setTimeout(r, 150)));
      expect(calls.length).toBe(was);
    });
  });
});

describe("AI로 고치기", () => {
  const OPTIONS = { actions: [{ key: "official", label: "공문체", description: "", instruction: false }], max_paragraphs: 5, max_chars: 500, max_instruction_chars: 50 };
  const claims = cellOf("claims", [para("c1", "점검 장치.")], { title: "청구항", allow: { blocks: ["paragraph"], bold: false, max_blocks: 9, max_chars: 100, ai: false } });
  const answer = { cell: "method", action: "official", status: "ok", message: "", notes: [], changes: [{ id: "m1", state: "changed", before: "처음 글", blocks: [para("m1", "고친 글")], diff: [{ op: "del", text: "처음" }, { op: "add", text: "고친" }, { op: "same", text: " 글" }], notices: [], dropped: [] }] };
  const button = () => screen.queryByRole("button", { name: "AI로 고치기" });
  const enter = (name: string) => act(() => screen.getByRole("textbox", { name: new RegExp(`^${name}`) }).focus());

  it("글 칸에서만 단추가 보인다 — 표·고르는 칸과 서버가 맡기지 않는 칸에서는 숨는다", async () => {
    open(docOf([...cells(), claims]), { "/v1/editor/ai/actions": OPTIONS });
    expect(await screen.findByRole("button", { name: "AI로 고치기" })).toBeDisabled(); // 아직 고른 문단이 없다
    enter("방법");
    expect(button()).toBeEnabled();
    enter("청구항");
    expect(button()).toBeNull();
    enter("과제명");
    expect(button()).toBeEnabled();
    act(() => within(document.querySelector<HTMLElement>('[data-cell="plan"]')!).getAllByRole("textbox")[0]!.focus());
    expect(button()).toBeNull();
  });
  it("꺼져 있거나 고칠 수 없는 문서에는 단추가 없다", async () => {
    const off = open(docOf(cells(), { ai: false }), { "/v1/editor/ai/actions": problem(404) });
    await screen.findByTestId("editor-doc");
    enter("방법");
    await new Promise((r) => setTimeout(r, 20));
    expect(button()).toBeNull();
    expect(off.calls.some((c) => String(c.url).includes("/ai/"))).toBe(false); // 없는 주소를 부르지 않는다 — 콘솔에 404 가 남지 않게
    cleanup();
    const { calls } = open(docOf(cells(), { editable: false, reason: "검토 중입니다." }), { "/v1/editor/ai/actions": OPTIONS });
    await screen.findByTestId("editor-doc");
    expect(button()).toBeNull();
    expect(calls.some((c) => String(c.url).includes("/ai/"))).toBe(false);
  });
  it("[적용]해야 글이 바뀌고, 패널의 입력 칸에서 누른 실행 취소는 문서를 건드리지 않는다", async () => {
    const user = userEvent.setup();
    const wish = { key: "custom", label: "직접 입력", description: "", instruction: true };
    open(undefined, { "/v1/editor/ai/actions": { ...OPTIONS, actions: [...OPTIONS.actions, wish] }, "/v1/editor/r1/ai/rewrite": answer });
    await screen.findByRole("button", { name: "AI로 고치기" });
    enter("방법");
    await user.click(button()!);
    const box = screen.getByRole("textbox", { name: /^방법/ });
    await user.click(await screen.findByRole("button", { name: "공문체" }));
    await user.click(screen.getByRole("button", { name: "고친 글 받기" }));
    await screen.findByTestId("rewrite-result");
    expect(box).toHaveTextContent("처음 글");
    await user.click(screen.getByRole("button", { name: "적용" }));
    await waitFor(() => expect(box).toHaveTextContent("고친 글"));
    expect(screen.queryByTestId("rewrite-panel")).toBeNull();
    await user.click(button()!);
    await user.click(await screen.findByRole("button", { name: "직접 입력" }));
    const own = screen.getByLabelText("고칠 방법");
    own.focus();
    fireEvent.compositionStart(own); // 패널에서 조합 중인 것은 문서의 조합이 아니다 — 문서의 단추가 기다리지 않는다
    await user.keyboard("{Control>}z{/Control}");
    expect(box).toHaveTextContent("고친 글");
    await user.click(screen.getByRole("button", { name: "실행 취소" }));
    expect(box).toHaveTextContent("처음 글");
  });
});
