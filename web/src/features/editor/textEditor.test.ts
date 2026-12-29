/** 글 칸의 편집기 — 나누기·합치기의 번호, 막은 꾸밈, 굵게 풀기, 실행 취소 순서 (ADR 0133). 한글 조합은 e2e(editor-ime.spec.ts). */
import type { Block, Cell, Saved } from "./api";
import { Desk } from "./desk";
import { cellOf, docOf, para } from "./testing";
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
  return { desk, handle, host, box, press, input };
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
  it("끝에서 나누면 새 번호만, 가운데서 나누면 뒤 조각이 근거를 이어받는다", () => {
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
