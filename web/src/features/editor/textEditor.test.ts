/** 글 칸의 편집기 — 나누기·합치기의 번호, 막은 꾸밈, 굵게 풀기, 실행 취소 순서 (ADR 0133). 한글 조합은 e2e(editor-ime.spec.ts). */
import type { Block, Cell, Saved } from "./api";
import { Desk, type CellHandle } from "./desk";
import { cellOf, docOf, para } from "./testing";
import type { EditorView } from "@tiptap/pm/view";
import { TextSelection } from "@tiptap/pm/state";
import { createTextCell } from "./textEditor";

const never = { autosave: () => new Promise<Saved>(() => {}), version: () => new Promise<Saved>(() => {}) };

function setup(blocks: Block[], over: Partial<Cell> = {}) {
  const cell = cellOf("method", blocks, over);
  const desk = new Desk(docOf([cell]), never, "scr");
  const host = document.createElement("div");
  document.body.append(host);
  const handle = createTextCell(host, cell, desk, new Map(), { labelledBy: "a", describedBy: "b" }, () => {});
  desk.add(handle);
  desk.entered("method");
  const box = host.querySelector<HTMLElement>("[contenteditable]")!;
  const press = (key: string, init: KeyboardEventInit = {}) => box.dispatchEvent(new KeyboardEvent("keydown", { key, code: key.length === 1 ? `Key${key.toUpperCase()}` : key, bubbles: true, cancelable: true, ...init }));
  const input = (inputType: string) => {
    const e = new InputEvent("beforeinput", { inputType, bubbles: true, cancelable: true });
    box.dispatchEvent(e);
    return e.defaultPrevented;
  };
  const view = () => (box as unknown as { editor: { view: EditorView } }).editor.view;
  return { desk, handle, host, box, press, input, view };
}
// jsdom 에는 글자 자리 계산이 없다
beforeAll(() => void Object.assign(Range.prototype, { getClientRects: () => [], getBoundingClientRect: () => new DOMRect() }));
afterEach(() => void document.body.replaceChildren());

describe("굵게 풀기", () => {
  it("서버가 알려 준 구절의 굵게만 푼다", () => {
    const { handle, box } = setup([para("s3:method:0", "이 문장은 전체를 굵게 한다", true)]);
    expect(handle.dropBold!("s3:method:0", "이 문장은 전체를 굵게 한다", false)).toBe(true);
    expect(box.querySelector("strong")).toBeNull();
  });
  it("뒤에 다시 나온 구절만 푼다 — 처음 것은 굵은 채", () => {
    const twice: Block = { kind: "paragraph", id: "s3:method:0", runs: [{ text: "핵심", bold: true }, { text: " 그리고 ", bold: false }, { text: "핵심", bold: true }] };
    const { handle, box, desk } = setup([twice]);
    expect(handle.dropBold!("s3:method:0", "핵심", true)).toBe(true);
    expect(box.querySelectorAll("strong")).toHaveLength(1);
    expect(box.querySelector("p")!.firstElementChild?.tagName).toBe("STRONG");
    expect(desk.canUndo).toBe(false); // 앱이 푼 것은 사람의 고침이 아니다
    expect(desk.session.unsent).toBe(false);
  });
});

describe("문단 나누기", () => {
  it("가운데서 나누면 앞 조각이 원래 번호를, 뒤 조각이 새 번호와 근거를 이어받을 자리(from)를 갖는다", () => {
    const { handle, press, view } = setup([para("s3:method:0", "하나둘")]);
    handle.focus("start");
    view().dispatch(view().state.tr.setSelection(TextSelection.create(view().state.doc, 3)));
    press("Enter");
    const [front, back] = handle.read();
    expect(front).toEqual(para("s3:method:0", "하나"));
    expect(back).toMatchObject({ from: "s3:method:0", runs: [{ text: "둘" }] });
    expect(back!.id).toMatch(/^n:scr:/);
    // 뒤 조각을 또 나눠도 근거는 처음 문단의 것
    const longer = view().state.tr.insertText("셋", 6);
    view().dispatch(longer.setSelection(TextSelection.create(longer.doc, 6)));
    press("Enter");
    expect(handle.read().map((b) => (b.kind === "paragraph" ? (b.from ?? null) : null)).slice(1)).toEqual(["s3:method:0", "s3:method:0"]);
  });
  it("끝에서 나누면 새 번호만 — 빈 문단은 보내지 않는다", () => {
    const { handle, press, desk } = setup([para("s3:method:0", "하나")]);
    handle.focus("end");
    press("Enter");
    expect(handle.read()).toEqual([para("s3:method:0", "하나")]); // 빈 문단은 보내지 않는다
    expect(desk.canUndo).toBe(true);
    desk.undo();
    expect(desk.canUndo).toBe(false);
  });
  it("맨 앞에서 나누면 글이 있는 쪽이 원래 번호를 지킨다", () => {
    const { handle, press, box } = setup([para("s3:method:0", "하나")]);
    handle.focus("start");
    press("Enter");
    expect(box.querySelectorAll("p")).toHaveLength(2);
    expect(handle.read()).toEqual([para("s3:method:0", "하나")]);
  });
  it("한 줄 칸에서는 나뉘지 않는다", () => {
    const { handle, press, box } = setup([para("s3:method:0", "제목")], { shape: "line" });
    handle.focus("end");
    press("Enter");
    expect(box.querySelectorAll("p")).toHaveLength(1);
  });
});

describe("한글 조합 중", () => {
  const composing = (box: HTMLElement, on: boolean) => box.dispatchEvent(new CompositionEvent(on ? "compositionstart" : "compositionend", { bubbles: true }));
  it("문단에 번호를 주지 않는다 — 번호가 바뀐 문단은 다시 그려져 조합이 깨진다", () => {
    const { view, box } = setup([para("s3:method:0", "하나")]);
    const paragraph = view().state.schema.nodes.paragraph!;
    composing(box, true);
    view().dispatch(view().state.tr.insert(0, paragraph.create({ bid: null, from: null }, view().state.schema.text("새"))));
    expect(view().state.doc.firstChild!.attrs.bid).toBeNull();
    composing(box, false);
  });
  it("굵게·실행 취소·저장 앞의 기다림은 조합이 끝난 뒤에 한다", async () => {
    const { desk, handle } = setup([para("a", "글")]);
    const undo = vi.spyOn(handle, "undo");
    desk.recorded("method");
    let done = false;
    desk.setComposing(true);
    desk.undo();
    void desk.finishTyping().then(() => (done = true));
    await new Promise((r) => setTimeout(r, 80));
    expect([undo.mock.calls.length, done]).toEqual([0, false]);
    desk.setComposing(false);
    await new Promise((r) => setTimeout(r, 80));
    expect([undo.mock.calls.length, done]).toEqual([1, true]);
  });
});

describe("문서를 바꾸는 동안(잠깐 멈춤)", () => {
  it("단축키로도 글이 바뀌지 않는다", () => {
    const { desk, handle } = setup([para("a", "글")]);
    handle.focus("end");
    handle.bold!();
    const [undo, bold] = [vi.spyOn(handle, "undo"), vi.spyOn(handle as Required<CellHandle>, "bold")];
    desk.recorded("method");
    desk.pause(true);
    desk.undo();
    desk.bold();
    expect([undo.mock.calls.length, bold.mock.calls.length, desk.canUndo]).toEqual([0, 0, true]);
    desk.pause(false);
    desk.undo();
    expect(undo).toHaveBeenCalledOnce();
  });
});

describe("서버가 지우고 저장한 글자", () => {
  const read = (h: { read(): Block[] }) => h.read().map((b) => (b.kind === "paragraph" ? b.runs.map((r) => r.text).join("") : ""));
  it("그 글자만 지운다 — 사람의 고침도 실행 취소 거리도 아니다", () => {
    const { handle, desk } = setup([{ kind: "paragraph", id: "a", runs: [{ text: "**별표** 넣은 ", bold: false }, { text: "굵은", bold: true }, { text: " 글 [doc:x]", bold: false }] }]);
    handle.clean!("a", "**별표** 넣은 굵은 글 [doc:x]", "별표 넣은 굵은 글");
    expect(handle.read()).toMatchObject([{ runs: [{ text: "별표 넣은 " }, { text: "굵은", bold: true }, { text: " 글" }] }]);
    expect([desk.canUndo, desk.session.unsent]).toEqual([false, false]);
  });
  it("보낸 뒤 고친 문단·지우기만으로 맞지 않는 문단은 그대로 둔다", () => {
    const { handle } = setup([para("a", "**별표** 글 더 씀")]);
    handle.clean!("a", "**별표** 글", "별표 글");
    handle.clean!("a", "**별표** 글 더 씀", "다른 글");
    expect(read(handle)).toEqual(["**별표** 글 더 씀"]);
  });
  it("빈칸뿐인 자리는 지우지 않는다 — 방금 친 띄어쓰기와 겹친 빈칸이 남아 다음 말이 붙지 않는다", () => {
    const after = (sent: string, stored: string) => {
      const { handle } = setup([para("a", sent)]);
      handle.clean!("a", sent, stored);
      return read(handle)[0];
    };
    expect(after("**별** 표 ", "별 표")).toBe("별 표 ");
    expect(after("**별**  두칸  글", "별 두칸 글")).toBe("별  두칸  글");
    expect(after("글 [doc:x] ", "글")).toBe("글 "); // 출처 표시는 지우고 끝의 빈칸은 둔다
    expect(after("앞 [doc:x] 뒤", "앞 뒤")).toBe("앞 뒤");
  });
  it("긴 문단은 알려 준 앞부분까지만", () => {
    const long = "가나다라마".repeat(60);
    const { handle } = setup([para("a", `**${long}** 끝**`)]);
    handle.clean!("a", `**${long}** 끝**`, long.slice(0, 200));
    expect(read(handle)).toEqual([`${long}** 끝**`]);
  });
});

describe("막은 꾸밈", () => {
  it("단축키·브라우저 메뉴의 기울임·밑줄·색은 막고 알린다", () => {
    const { desk, press, input, box } = setup([para("a", "글")]);
    press("i", { ctrlKey: true });
    press("u", { ctrlKey: true });
    expect(input("formatFontColor")).toBe(true);
    expect(input("insertUnorderedList")).toBe(true);
    expect(desk.messages.map((m) => m.split("은(는)")[0])).toEqual(["기울임", "밑줄", "글자 색", "목록"]);
    expect(box.innerHTML).not.toMatch(/<(em|i|u|ul|span)\b/);
  });
  it("굵게가 없는 칸은 굵게도 알리고 만다", () => {
    const { desk, input, box } = setup([para("a", "글", true)], { allow: { blocks: ["paragraph"], bold: false, max_blocks: 1, max_chars: 100 } });
    expect(box.querySelector("strong")).toBeNull();
    expect(box.textContent).toBe("글"); // 모양만 풀리고 글은 남는다
    expect(input("formatBold")).toBe(true);
    expect(desk.messages[0]).toContain("굵은 글씨");
    expect(desk.marks.canBold).toBe(false);
  });
});

it("커서가 다른 곳에 있을 때 브라우저가 보낸 실행 취소는 막기만 하고 문서를 바꾸지 않는다", () => {
  const { desk, handle, input, box } = setup([para("a", "글")]);
  const undo = vi.spyOn(desk, "undo").mockImplementation(() => {});
  box.blur();
  expect(input("historyUndo")).toBe(true);
  expect(undo).not.toHaveBeenCalled();
  handle.focus("end");
  expect(input("historyUndo")).toBe(true);
  expect(undo).toHaveBeenCalledOnce();
});

describe("비신뢰 글", () => {
  it("글에 든 태그는 글자로만 보인다", () => {
    const { box } = setup([para("a", "<img src=x onerror=alert(1)>")]);
    expect(box.querySelector("img")).toBeNull();
    expect(box.textContent).toContain("<img src=x");
  });
  it("앱이 붙인 글은 고칠 수 없는 자리에 두고 저장에 싣지 않는다", () => {
    const { host, box, handle } = setup([para("a", "글"), { kind: "paragraph", id: "x", locked: true, runs: [{ text: "앱의 글", bold: false }] }]);
    expect((host.querySelector(".ed-appended") as HTMLElement).contentEditable).toBe("false");
    expect(box.textContent).toContain("보기만");
    expect(handle.read()).toEqual([para("a", "글")]);
  });
});

describe("출처 번호", () => {
  const cited = (id: string, text: string, mark: string): Block => ({ kind: "paragraph", id, runs: [{ text, bold: false }], mark });
  const marks = (box: HTMLElement) => Array.from(box.querySelectorAll("p"), (p) => p.dataset.mark ?? null);
  it("글이 아니라 문단에 단 표시다 — 보내지 않고, 복사하지도 않고, 고쳐도 남는다", () => {
    const { handle, box, view, desk } = setup([cited("s3:method:0", "하나", "[1][2]"), para("s3:method:1", "둘")]);
    expect(marks(box)).toEqual(["[1][2]", null]);
    expect(box.textContent).toBe("하나둘");
    view().dispatch(view().state.tr.insertText("!", 3));
    expect(marks(box)).toEqual(["[1][2]", null]);
    expect(handle.read()).toEqual([para("s3:method:0", "하나!"), para("s3:method:1", "둘")]);
    expect(desk.session.unsent).toBe(true);
  });
  it("저장한 뒤 서버가 정한 번호로 바꾼다 — 글·커서·실행 취소는 그대로", () => {
    const { handle, box, press, view, desk } = setup([cited("s3:method:0", "하나둘", "[1]")]);
    view().dispatch(view().state.tr.setSelection(TextSelection.create(view().state.doc, 3)));
    press("Enter");
    expect(marks(box)).toEqual(["[1]", null]);
    const [front, back] = handle.read();
    desk.ids.learn({ [front!.id]: "s4:method:0", [back!.id]: "s4:method:1" });
    const at = view().state.selection.from;
    desk.remark(docOf([cellOf("method", [cited("s4:method:0", "하나", "[2]"), cited("s4:method:1", "둘", "[2]")])]));
    expect(marks(box)).toEqual(["[2]", "[2]"]);
    expect(view().state.selection.from).toBe(at);
    expect(box.textContent).toBe("하나둘");
    desk.undo();
    expect(handle.read()).toMatchObject([{ id: "s4:method:0", runs: [{ text: "하나둘" }] }]);
  });
  it("한글을 조합하는 동안에는 기다린다", async () => {
    const { box, desk } = setup([cited("s3:method:0", "하나", "[1]")]);
    desk.setComposing(true);
    desk.remark(docOf([cellOf("method", [cited("s3:method:0", "하나", "[9]")])]));
    expect(marks(box)).toEqual(["[1]"]);
    desk.setComposing(false);
    await vi.waitFor(() => expect(marks(box)).toEqual(["[9]"]));
  });
});
