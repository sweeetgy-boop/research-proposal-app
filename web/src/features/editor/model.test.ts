import type { Block, EditDoc } from "./api";
import { asClipboard, bulletAttrs, conflictTitle, differences, grouped, leftoverCells, overlay, sameContent, statusText, textOf } from "./model";
import { cellOf, docOf, para } from "./testing";
import { UndoOrder, ValueHistory } from "./undo";

const table: Block = {
  kind: "table", id: "t", fixed_rows: false, max_rows: 10, columns: [{ key: "what", title: "내용" }, { key: "when", title: "때" }],
  rows: [{ key: "r0", title: "1년차", cells: { what: "조사", when: "3월" } }, { key: "r1", title: "2년차", cells: { what: " ", when: "" } }],
};
const choice: Block = { kind: "choice", id: "c", multiple: true, options: [{ key: "a", label: "가" }, { key: "b", label: "나" }], selected: ["b"] };
const figure: Block = { kind: "figure", id: "g:1", source: "figure", caption: "그림", figure_id: "f1" };

describe("글 읽기와 견주기", () => {
  it("표는 줄마다, 선택은 고른 것만, 그림은 빼고", () => {
    expect(textOf([para("a", " 하나 "), figure, table, choice])).toBe("하나\n1년차 · 조사 · 3월\n나");
  });
  it("글이 다른 칸만 문서 순서로", () => {
    const latest = docOf([cellOf("a", [para("1", "같다")]), cellOf("b", [para("2", "저장된 글")])]);
    const mine = [{ key: "b", blocks: [para("9", "내 글")] }, { key: "a", blocks: [para("8", "같다")] }];
    expect(differences(mine, latest)).toMatchObject([{ cell: { key: "b" }, mineText: "내 글", sameText: false }]);
  });
  it("글이 같아도 굵은 자리·표의 열·고른 것이 다르면 다른 글이다 — 번호·이어 붙인 자리·빈 줄·그림은 같은 글이다", () => {
    const runs = (...r: [string, boolean][]): Block => ({ kind: "paragraph", id: "p", runs: r.map(([text, bold]) => ({ text, bold })) });
    expect(sameContent([runs(["가", true], ["나", false])], [runs(["가나", false])])).toBe(false);
    expect(sameContent([runs([" 가", false], ["나 ", false]), runs([" ", false]), figure], [runs(["가나", false])])).toBe(true);
    // 가운데만 굵은 글 — 앞뒤 조각이 같아도 굵은 자리가 다르면 다른 글
    const middle = [runs(["가나", false], ["다라", true], ["마바", false])];
    expect(sameContent(middle, [runs(["가나다라마바", false])])).toBe(false);
    expect(sameContent(middle, [runs(["가나다", false], ["라마", true], ["바", false])])).toBe(false);
    expect(sameContent(middle, [runs(["가", false], ["나", false], ["다", true], ["라", true], ["마바", false])])).toBe(true);
    if (table.kind !== "table" || choice.kind !== "choice") return;
    const cells = (what: string, when: string): Block => ({ ...table, rows: [{ key: "x", title: "1년차", cells: { what, when } }] });
    expect(sameContent([cells("100", "")], [cells("", "100")])).toBe(false);
    expect(sameContent([choice], [{ ...choice, selected: [] }])).toBe(false);
    const latest = docOf([cellOf("a", [runs(["가나", false])])]);
    const mine = [{ key: "a", blocks: [runs(["가", true], ["나", false])] }];
    expect(differences(mine, latest)).toMatchObject([{ sameText: true }]);
    expect(differences(mine, latest, true)).toEqual([]); // 글만 남은 이전 글
  });
  it("고른 칸만 얹고, 그림은 최신 것을 두고, 고칠 수 없게 된 칸에는 얹지 않는다", () => {
    const latest = docOf([cellOf("a", [para("1", "저장된 글"), figure]), cellOf("b", [para("2", "둘")]), cellOf("c", [para("3", "셋")], { state: "signature" })]);
    const mine = ["a", "b", "c"].map((key) => ({ key, blocks: [para(`m${key}`, "내 글")] }));
    const out = overlay(latest, mine, new Set(["a", "c"]));
    expect(out.changed).toEqual(["a"]);
    expect(out.doc.cells.map((c) => textOf(c.blocks))).toEqual(["내 글", "둘", "셋"]);
    expect(out.doc.cells[0]!.blocks).toContain(figure);
    expect(textOf(latest.cells[0]!.blocks)).toBe("저장된 글");
  });
  it("남은 이전 글은 글 칸만 가져온다 — 한 줄 칸은 한 문단으로", () => {
    const doc: EditDoc = docOf([cellOf("title", [], { shape: "line" }), cellOf("body", []), cellOf("plan", [table], { shape: "table" })]);
    let n = 0;
    const cells = leftoverCells({ id: "l1", base_version: 2, saved_at: "", cells: [{ key: "title", title: "", text: "첫\n둘" }, { key: "body", title: "", text: "하나\n\n둘" }, { key: "plan", title: "", text: "표" }] }, doc, () => `n:${++n}`);
    expect(cells.map((c) => [c.key, c.blocks.map((b) => textOf([b]))])).toEqual([["title", ["첫 둘"]], ["body", ["하나", "둘"]]]);
  });
  it("복사할 글·묶음·문구", () => {
    expect(asClipboard([{ title: "가", text: "1" }, { title: "나", text: "2" }])).toBe("[가]\n1\n\n[나]\n2");
    expect(grouped([cellOf("a", []), cellOf("b", []), cellOf("c", [], { group: "2" })]).map((g) => g.cells.length)).toEqual([2, 1]);
    expect(conflictTitle({ by: "ai" } as never)).toContain("AI");
    expect(conflictTitle(null)).toBe(conflictTitle({ by: "새 값" } as never));
    expect(statusText({ kind: "offline", detail: "" }, false)).toContain("저장하지 못했습니다");
    expect(statusText({ kind: "clean" }, false)).toBe("모두 저장됨");
  });
});

describe("실행 취소 순서", () => {
  it("칸을 넘나들며 마지막에 고친 것부터, 새로 고치면 다시 실행할 것은 사라진다", () => {
    const u = new UndoOrder();
    u.push("a");
    u.push("b");
    expect([u.undo(), u.undo(), u.undo()]).toEqual(["b", "a", null]);
    expect(u.redo()).toBe("a");
    u.push("c");
    expect([u.last, u.next]).toEqual(["c", null]);
    expect([u.undo(), u.undo()]).toEqual(["c", "a"]);
  });
  it("표 — 같은 칸을 이어 치면 한 묶음", () => {
    let t = 0;
    const h = new ValueHistory<string>(800, () => t);
    expect(h.record("", "r0/a")).toBe(true);
    t = 500;
    expect(h.record("하", "r0/a")).toBe(false);
    expect(h.record("하나", "r0/b")).toBe(true);
    expect(h.undo("하나둘")).toBe("하나");
    expect(h.undo("하나")).toBe("");
    expect(h.redo("")).toBe("하나");
  });
});

it("머리표 — 순서 자리가 있으면 번호로 센다", () => {
  expect(bulletAttrs("")).toEqual({});
  expect(bulletAttrs("•")).toEqual({ "data-bullet": "on", style: { "--ed-bullet": '"•"' } });
  expect(bulletAttrs("【청구항 {n}】")).toEqual({ "data-bullet": "number", style: { "--ed-bullet": '"【청구항 "', "--ed-bullet-after": '"】"' } });
});
