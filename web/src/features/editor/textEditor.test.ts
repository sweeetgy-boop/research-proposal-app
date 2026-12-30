/** 글 칸의 편집기 — 나누기·합치기의 번호, 막은 꾸밈, 굵게 풀기, 실행 취소 순서 (ADR 0133). 한글 조합은 e2e(editor-ime.spec.ts). */
import type { Block, Cell, Saved } from "./api";
import { Desk, GONE, landIn, spotIn, type CellHandle } from "./desk";
import { cellOf, docOf, para, savedAs } from "./testing";
import type { EditorView } from "@tiptap/pm/view";
import { TextSelection } from "@tiptap/pm/state";
import { createTextCell } from "./textEditor";

const never = { autosave: () => new Promise<Saved>(() => {}), version: () => new Promise<Saved>(() => {}) };

function setup(blocks: Block[], over: Partial<Cell> = {}, landing: ReturnType<Desk["spot"]> = null) {
  const cell = cellOf("method", blocks, over);
  const desk = new Desk(docOf([cell]), never, "scr", landing);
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

describe("새로 그린 화면의 커서", () => {
  it("고른 자리를 잇고, 글이 짧아졌으면 끝으로 간다. 커서가 없던 칸은 자리도 없다", () => {
    const one = setup([para("s3:method:0", "하나둘셋")]);
    expect(one.desk.spot()).toBeNull();
    one.handle.focus("start");
    one.view().dispatch(one.view().state.tr.setSelection(TextSelection.create(one.view().state.doc, 2, 4)));
    const spot = one.desk.spot();
    expect(spot).toMatchObject({ key: "method", at: { from: 2, to: 4 } });
    for (const [text, from, to] of [["하나둘셋", 2, 4], ["하", 2, 2]] as const) {
      const two = setup([para("s3:method:0", text)], {}, spot);
      expect(document.activeElement).toBe(two.box);
      expect(two.view().state.selection).toMatchObject({ from, to });
    }
  });
  it("굵게를 켜 두고 아직 치지 않은 자리도 잇는다", () => {
    const one = setup([para("s3:method:0", "하나")]);
    one.handle.focus("end");
    one.handle.bold!();
    const two = setup([para("s3:method:0", "하나")], {}, one.desk.spot());
    expect(two.desk.marks.bold).toBe(true);
    two.view().dispatch(two.view().state.tr.insertText("둘", 3).ensureMarks(two.view().state.storedMarks ?? []));
    expect(two.desk.canUndo).toBe(true);
    // 굵은 글의 끝에서 굵게를 꺼 둔 자리
    const three = setup([para("s3:method:0", "하나", true)]);
    three.handle.focus("end");
    three.handle.bold!();
    const four = setup([para("s3:method:0", "하나", true)], {}, three.desk.spot());
    expect(four.desk.marks.bold).toBe(false);
  });
  it("빈 줄은 새로 그릴 때만 옮긴다 — 저장·보관에는 없다", () => {
    const one = setup([para("s3:method:0", "하나"), para("s3:method:1", "둘")]);
    one.handle.focus("start");
    one.view().dispatch(one.view().state.tr.setSelection(TextSelection.create(one.view().state.doc, 3)));
    one.press("Enter");
    one.press("Enter");
    expect(one.desk.mine()[0]!.blocks).toHaveLength(2);
    expect(one.desk.read(["method"])[0]!.blocks).toHaveLength(2);
    const { blocks } = one.desk.moving()[0]!;
    expect(blocks).toHaveLength(4);
    const two = setup(blocks, {}, one.desk.spot());
    expect(Array.from(two.box.querySelectorAll("p"), (p) => p.textContent)).toEqual(["하나", "", "", "둘"]);
    two.view().dispatch(two.view().state.tr.insertText("셋"));
    expect(two.handle.read().map((b) => (b.kind === "paragraph" ? b.runs[0]!.text : ""))).toEqual(["하나", "셋", "둘"]);
    expect(two.handle.read()[0]!.id).toBe("s3:method:0");
    expect(two.handle.read()[2]!.id).toBe("s3:method:1");
  });
  it("표의 입력 자리도 — 몇 번째 자리의 어느 글자였는지", () => {
    document.body.innerHTML = "<div><textarea>가나</textarea><textarea>다라마</textarea></div>";
    const box = document.body.firstElementChild as HTMLElement;
    expect(spotIn(box, "textarea")).toBeNull();
    landIn(box, "textarea", { nth: 1, from: 1, to: 2 });
    expect(document.activeElement).toBe(box.lastElementChild);
    expect(spotIn(box, "textarea")).toEqual({ nth: 1, from: 1, to: 2 });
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

  const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);
  describe("화면을 새로 그려도 되는 때(quiet)", () => {
    beforeEach(() => void vi.useFakeTimers());
    afterEach(() => void vi.useRealTimers());
    const watch = () => {
      const made = setup([para("s3:method:0", "글")]);
      const blur = vi.spyOn(HTMLElement.prototype, "blur");
      let at: number | null = null;
      const ask = () => void made.desk.quiet().then(() => (at = Date.now()));
      return { ...made, blur, ask, came: () => at !== null };
    };
    it("조합이 저절로 끝날 때까지 — 초점을 빼서 끊지 않는다", async () => {
      const { desk, ask, came, blur } = watch();
      desk.setComposing(true);
      ask();
      await pass(10 * 60_000);
      expect([came(), blur.mock.calls.length]).toEqual([false, 0]);
      desk.setComposing(false);
      await pass(30);
      expect(came()).toBe(false); // 마지막 글자가 아직 담기지 않았을 수 있다
      await pass(40);
      expect(came()).toBe(true);
    });
    it("조합이 끝나자마자 물어도 마지막 글자가 담길 때까지", async () => {
      const { desk, ask, came } = watch();
      desk.setComposing(true);
      desk.setComposing(false);
      desk.setComposing(false); // 초점이 나간 알림이 뒤따라 온다
      ask();
      await pass(30);
      expect(came()).toBe(false);
      await pass(40);
      expect(came()).toBe(true);
    });
    it("글쇠를 오래 눌러 조합이 끝나고 곧 다시 시작하는 동안에는 계속 기다린다", async () => {
      const { desk, ask, came } = watch();
      desk.setComposing(true);
      ask();
      for (let i = 0; i < 100; i++) {
        desk.setComposing(false);
        await pass(20);
        desk.setComposing(true);
        await pass(20);
      }
      expect(came()).toBe(false);
      desk.setComposing(false);
      await pass(70);
      expect(came()).toBe(true);
    });
    it("AI 고치기 패널이 열려 있는 동안에도 — 적던 요청이 사라지지 않게", async () => {
      const { desk, ask, came } = watch();
      desk.setAside(true);
      ask();
      await pass(60_000);
      expect(came()).toBe(false);
      desk.setComposing(true);
      desk.setAside(false);
      await pass(1_000);
      expect(came()).toBe(false);
      desk.setComposing(false);
      await pass(70);
      expect(came()).toBe(true);
    });
    it("패널을 닫으면 곧 — 다시 조합할 때까지 기다리지 않는다", async () => {
      const { desk, ask, came } = watch();
      desk.setAside(true);
      ask();
      await pass(100);
      desk.setAside(false);
      await pass(0);
      expect(came()).toBe(true);
    });
    it("조합하지 않으면 바로", async () => {
      const { ask, came, desk } = watch();
      desk.setComposing(false); // 조합 없이 초점만 나갔다
      ask();
      await pass(0);
      expect(came()).toBe(true);
    });
    it("조합하는 동안 잠겨도 끝난 뒤에 잠근다", async () => {
      const { desk, handle } = watch();
      const lock = vi.spyOn(handle, "lock");
      desk.setComposing(true);
      desk.pause(true);
      expect(lock).not.toHaveBeenCalled();
      desk.setComposing(false);
      await pass(70);
      expect(lock).toHaveBeenLastCalledWith(true);
      desk.pause(false);
      expect(lock).toHaveBeenLastCalledWith(false);
    });
  });
});

describe("앞 화면에서 보낸 내 저장이 뒤늦게 닿았을 때(follow)", () => {
  const two = (a: string, b: string, rev = 1) => docOf([cellOf("method", [para("s3:method:0", a)]), cellOf("other", [para("s3:other:0", b)])], { rev });
  const desk = () => {
    const made = new Desk(two("방법", "옛 글", 0), never, "scr");
    const locks: Record<string, boolean> = {};
    const undo = vi.fn();
    for (const key of ["method", "other"]) made.add({ key, read: () => [para(`s3:${key}:0`, "x")], undo, redo: undo, focus: () => {}, lock: (on) => void (locks[key] = on), spot: () => null, land: () => {} } as CellHandle);
    return { made, locks, undo };
  };
  it("고치던 칸이 아니면 서버의 번호로 이어 가고, 옛 글이 된 칸만 잠근다", () => {
    const { made, locks, undo } = desk();
    made.changed("method");
    made.recorded("method");
    made.follow(two("방법", "늦게 닿은 글"));
    expect(made.session.rev).toBe(1);
    expect(made.session.working).toBe(true);
    expect(locks).toEqual({ method: false, other: true });
    made.undo();
    expect(undo).toHaveBeenCalledOnce(); // 옛 글이 되지 않은 칸은 그대로 되돌린다
    made.session.stop();
  });
  it("옛 글이 된 칸은 실행 취소도 AI 고친 글도 받지 않는다 — 단추도 꺼진다", async () => {
    const { made, undo } = desk();
    const replace = vi.fn(() => "");
    made.add({ key: "other", read: () => [para("s3:other:0", "옛 글")], undo, redo: undo, focus: () => {}, lock: () => {}, spot: () => null, land: () => {}, replace } as CellHandle);
    made.recorded("other");
    expect(made.canUndo).toBe(true);
    made.follow(two("방법", "늦게 닿은 글"));
    expect(made.canUndo).toBe(false);
    made.undo();
    expect(undo).not.toHaveBeenCalled();
    expect(await made.replace("other", [])).toContain("적용하지 않았습니다");
    expect(replace).not.toHaveBeenCalled();
    expect(await made.replace("method", [])).toBe(GONE); // 다른 칸은 그 칸이 답한다
  });
  it("내가 이미 저장한 글은 남이 바꾼 것으로 보지 않는다", async () => {
    const sent = [para("s3:method:0", "x")];
    for (const [rev, seen] of [[1, "x"], [0, "방법"]] as const) {
      const made = new Desk(two("방법", "옛 글", 0), { ...never, autosave: () => Promise.resolve(savedAs({ rev })) }, "scr");
      made.add({ key: "method", read: () => sent, lock: () => {} } as unknown as CellHandle);
      made.changed("method");
      await made.session.flush();
      // rev 0 = 서버가 다듬으니 연 글과 같았다
      made.follow(two(seen, "늦게 닿은 글", 2));
      expect(made.session.rev).toBe(2);
      made.session.stop();
    }
  });
  it("고치던 칸이 바뀌었거나 새 버전이 생겼으면 잇지 않는다 — 부딪힌 것으로 알려 견주게 한다", () => {
    for (const server of [two("남의 방법", "옛 글"), { ...two("방법", "늦게 닿은 글"), version: 4 }]) {
      const { made, locks } = desk();
      made.changed("method");
      made.follow(server);
      expect([made.session.version, made.session.rev]).toEqual([3, 0]);
      expect(locks.other).not.toBe(true);
      made.session.stop();
    }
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

describe("고친 글 넣기", () => {
  const A = "s3:method:0";
  const text = (id: string, t: string, over = {}) => ({ kind: "paragraph" as const, id, runs: [{ text: t, bold: false }], ...over });
  const lines = (box: HTMLElement) => Array.from(box.querySelectorAll("p"), (p) => p.textContent);
  const three = () => setup([para(A, "첫 문단"), para("s3:method:1", "둘째 문단"), para("s3:method:2", "셋째 문단")]);

  it("고른 문단만 한 번에 바꾸고, 실행 취소 한 번으로 돌아간다. 첫 문단은 번호를, 나눈 문단은 근거를 잇는다", async () => {
    const { desk, box, handle } = three();
    const why = await desk.replace("method", [
      { sent: text(A, "첫 문단"), blocks: [text(A, "고친 첫 문단"), text("n:ai-1", "나눈 문단", { from: A })] },
      { sent: text("s3:method:2", "셋째 문단"), blocks: [text("s3:method:2", "고친 셋째")] },
    ]);
    expect(why).toBe("");
    expect(lines(box)).toEqual(["고친 첫 문단", "나눈 문단", "둘째 문단", "고친 셋째"]);
    const sent = handle.read() as { id: string; from?: string }[];
    expect(sent.map((b) => b.id)).toEqual([A, expect.stringMatching(/^n:scr:/), "s3:method:1", "s3:method:2"]);
    expect(sent.map((b) => b.from)).toEqual([undefined, A, undefined, undefined]);
    expect(desk.session.unsent).toBe(true);
    desk.undo();
    expect(lines(box)).toEqual(["첫 문단", "둘째 문단", "셋째 문단"]);
    expect(desk.canUndo).toBe(false);
    desk.redo();
    expect(lines(box)).toHaveLength(4);
  });
  it("앞뒤로 친 글과 한 묶음이 되지 않는다", async () => {
    const { desk, box, view } = setup([para(A, "첫 문단")]);
    view().dispatch(view().state.tr.insertText("더 ", 1));
    await desk.replace("method", [{ sent: text(A, "더 첫 문단"), blocks: [text(A, "고친 글")] }]);
    view().dispatch(view().state.tr.insertText("!", view().state.selection.from));
    expect(lines(box)).toEqual(["고친 글!"]);
    desk.undo();
    expect(lines(box)).toEqual(["고친 글"]);
    desk.undo();
    expect(lines(box)).toEqual(["더 첫 문단"]);
    desk.undo();
    expect(lines(box)).toEqual(["첫 문단"]);
  });
  it.each([
    ["글이 바뀜", (d: ReturnType<typeof three>) => d.view().dispatch(d.view().state.tr.insertText("!", 1))],
    ["굵게만 바뀜", (d: ReturnType<typeof three>) => d.view().dispatch(d.view().state.tr.addMark(1, 3, d.view().state.schema.marks.bold!.create()))],
    ["문단이 없어짐", (d: ReturnType<typeof three>) => d.view().dispatch(d.view().state.tr.delete(0, d.view().state.doc.firstChild!.nodeSize))],
  ])("하나라도 달라졌으면 아무것도 바꾸지 않고 까닭을 돌려준다 — %s", async (_n, change) => {
    const it_ = three();
    change(it_);
    const before = it_.box.innerHTML;
    const why = await it_.desk.replace("method", [
      { sent: text("s3:method:1", "둘째 문단"), blocks: [text("s3:method:1", "고친 둘째")] },
      { sent: text(A, "첫 문단"), blocks: [text(A, "고친 첫 문단")] },
    ]);
    expect(why).toContain("글이 바뀌어 적용하지 않았습니다");
    expect(it_.box.innerHTML).toBe(before);
  });
  it("기다리는 사이 저장해 번호가 바뀌어도 그 문단을 찾는다", async () => {
    const { desk, box } = setup([para(A, "첫 문단")]);
    desk.ids.learn({ [A]: "s4:method:0" });
    expect(await desk.replace("method", [{ sent: text(A, "첫 문단"), blocks: [text(A, "고친 글")] }])).toBe("");
    expect(lines(box)).toEqual(["고친 글"]);
    desk.ids.learn({ "s4:method:0": "s5:method:0" });
    expect(await desk.replace("method", [{ sent: text("s4:method:0", "고친 글"), blocks: [text("s4:method:0", "또 고친 글")] }])).toBe("");
    expect(lines(box)).toEqual(["또 고친 글"]);
  });
  it("칸의 문단 수를 넘기지 않고, 굵게가 없는 칸에는 굵게 없이 넣는다", async () => {
    const { desk, box } = setup([para(A, "첫 문단")], { allow: { blocks: ["paragraph"], bold: false, max_blocks: 2, max_chars: 100 } });
    const bold = { kind: "paragraph" as const, id: A, runs: [{ text: "굵은 글", bold: true }] };
    expect(await desk.replace("method", [{ sent: text(A, "첫 문단"), blocks: [bold, text("n:1", "나"), text("n:2", "다")] }])).toContain("2개까지");
    expect(lines(box)).toEqual(["첫 문단"]);
    expect(await desk.replace("method", [{ sent: text(A, "첫 문단"), blocks: [bold] }])).toBe("");
    expect(box.querySelector("strong")).toBeNull();
  });
  it("잠겼거나 부딪힌 동안에는 넣지 않는다", async () => {
    const { desk, box } = setup([para(A, "첫 문단")]);
    const change = [{ sent: text(A, "첫 문단"), blocks: [text(A, "고친 글")] }];
    desk.pause(true);
    expect(await desk.replace("method", change)).toContain("지금은 이 문서를 고칠 수 없어");
    desk.pause(false);
    desk.session.status = { kind: "conflict", conflict: null, detail: "" };
    expect(await desk.replace("method", change)).toContain("어느 글을 쓸지 먼저");
    expect(lines(box)).toEqual(["첫 문단"]);
  });
  it("조합하던 글자가 담긴 뒤에 견준다", async () => {
    const { desk, box, view } = setup([para(A, "첫 문단")]);
    desk.setComposing(true);
    const done = desk.replace("method", [{ sent: text(A, "첫 문단"), blocks: [text(A, "고친 글")] }]);
    view().dispatch(view().state.tr.insertText("한", 1));
    expect(lines(box)).toEqual(["한첫 문단"]);
    desk.setComposing(false);
    expect(await done).toContain("글이 바뀌어");
    expect(lines(box)).toEqual(["한첫 문단"]);
  });
});
