/** 중립 문서 ↔ 편집기 — 왕복해도 글·굵게·번호·근거 표시가 같다 (ADR 0133) */
import type { Block, Run } from "./api";
import { fromTiptap } from "./fromTiptap";
import { IdLedger, idMaker, newScreenId } from "./ids";
import { para } from "./testing";
import { fitted, toTiptap } from "./toTiptap";

const round = (blocks: Block[], ledger = new IdLedger()) => fromTiptap(toTiptap(blocks, idMaker("x")), ledger, idMaker("y"));
const r = (text: string, bold = false): Run => ({ text, bold });

describe("왕복", () => {
  it.each<[string, Block[]]>([
    ["문단·굵게", [{ kind: "paragraph", id: "s3:a:0", runs: [r("앞 "), r("굵은 말", true), r(" 뒤")] }, para("s3:a:1", "둘째")]],
    ["특수 글자·빈칸", [para("s3:a:0", "  <b>글자</b> & \"따옴표\" 　전각  두칸  ")]],
    ["제목·목록", [{ kind: "heading", id: "h1", level: 2, runs: [r("제목")] }, { kind: "list", id: "l1", ordered: true, items: [[r("하나")], [r("둘", true)]] }, { kind: "list", id: "l2", ordered: false, items: [[r("셋")]] }]],
  ])("%s", (_name, blocks) => {
    expect(round(blocks)).toEqual(blocks);
  });
  it("그림과 앱이 붙인 글은 편집기에 들어가지도, 저장에 실리지도 않는다", () => {
    const figure: Block = { kind: "figure", id: "g:f1", source: "figure", caption: "체계", figure_id: "f1" };
    const locked: Block = { kind: "paragraph", id: "x:1", locked: true, runs: [r("앱의 글")] };
    expect(round([para("a", "글"), figure, locked])).toEqual([para("a", "글")]);
    expect(round([figure])).toEqual([]);
  });
  it("빈 칸은 빈 문단 하나로 열리고 빈 채로 저장된다", () => {
    expect(toTiptap([], idMaker("x")).content).toHaveLength(1);
    expect(round([])).toEqual([]);
    expect(round([para("a", "   ")])).toEqual([]);
  });
});

describe("칸이 받지 않는 모양이 저장돼 있으면 글은 두고 모양만 푼다", () => {
  const list: Block = { kind: "list", id: "l", ordered: false, items: [[r("하나", true)], [r("둘")]] };
  it("제목·목록·굵게 → 문단", () => {
    const out = fitted([{ kind: "heading", id: "h", level: 1, runs: [r("제목", true)] }, list], { blocks: ["paragraph"], bold: false }, false, idMaker("f"));
    expect(out).toEqual([para("h", "제목"), para("l", "하나"), para("n:f:1", "둘")]);
  });
  it("한 줄 칸의 여러 문단 → 한 문단", () => {
    expect(fitted([para("a", "하나"), para("b", "둘")], { blocks: ["paragraph"], bold: true }, true, idMaker("f"))).toEqual([
      { kind: "paragraph", id: "a", runs: [r("하나"), r(" "), r("둘")] },
    ]);
  });
});

describe("번호", () => {
  const doc = (nodes: { bid?: string | null; from?: string; text: string }[]) => ({
    type: "doc",
    content: nodes.map((n) => ({ type: "paragraph", attrs: { bid: n.bid ?? null, from: n.from ?? null }, content: [{ type: "text", text: n.text }] })),
  });
  it("같은 번호가 둘이면 뒤의 것은 새 번호 + from", () => {
    expect(fromTiptap(doc([{ bid: "s3:a:0", text: "앞" }, { bid: "s3:a:0", text: "뒤" }]), new IdLedger(), idMaker("y"))).toEqual([
      para("s3:a:0", "앞"),
      { ...para("n:y:1", "뒤"), from: "s3:a:0" },
    ]);
  });
  it("저장 응답의 번호 표를 이어서 적용하고, 저장된 문단은 from 을 다시 보내지 않는다", () => {
    const ids = new IdLedger();
    const nodes = doc([{ bid: "s3:a:0", text: "앞" }, { bid: "n:y:1", from: "s3:a:0", text: "뒤" }]);
    expect(fromTiptap(nodes, ids, idMaker("z"))[1]).toMatchObject({ id: "n:y:1", from: "s3:a:0" });
    ids.learn({ "s3:a:0": "s4:a:0", "n:y:1": "s4:a:1" });
    ids.learn({ "s4:a:0": "s5:a:0", "s4:a:1": "s5:a:1" });
    expect(fromTiptap(nodes, ids, idMaker("z"))).toEqual([para("s5:a:0", "앞"), para("s5:a:1", "뒤")]);
    // 늦게 온 같은 표를 한 번 더 적용해도 그대로
    ids.learn({ "s4:a:0": "s5:a:0" });
    expect(ids.current("s3:a:0")).toBe("s5:a:0");
  });
  it("화면이 만드는 번호는 n: 으로 시작하고 40자까지, 겹치지 않는다", () => {
    const screen = newScreenId();
    expect(screen).toMatch(/^[a-z2-7]{12}$/);
    const next = idMaker(screen);
    const made = Array.from({ length: 2000 }, next);
    expect(new Set(made).size).toBe(2000);
    expect(made.every((id) => id.startsWith("n:") && id.length <= 40)).toBe(true);
  });
});
