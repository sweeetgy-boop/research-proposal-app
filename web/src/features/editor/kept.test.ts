/** 보관함 — 쌓이고, 사람이 버리거나 문서에 그대로 있을 때만 빠지고, 남아 있으면 창을 닫을 때 붙잡는다 (ADR 0133) */
import { drop, keptOf, sending, sent, shown, stow, type MineCell } from "./kept";
import { textOf } from "./model";
import { cellOf, docOf, para } from "./testing";

const mine = (key: string, text: string): MineCell => ({ key, own: true, blocks: [para(`n:${text}`, text)] });
const screen = (name: string, ...cells: MineCell[]) => ({ doc: { ref: "r1" }, screen: name, loose: () => cells });
const held = () => keptOf("r1").map((k) => k.cells.map((c) => textOf(c.blocks)));
const closing = () => {
  const e = new Event("beforeunload", { cancelable: true });
  window.dispatchEvent(e);
  return e.defaultPrevented;
};
afterEach(() => keptOf("r1").forEach((k) => drop("r1", k.id)));

it("덮지 않고 쌓는다 — 새 것 먼저, 하나를 버려도 나머지는 남는다", () => {
  stow(screen("s1", mine("a", "첫 글")));
  stow(screen("s2", mine("a", "둘째 글")));
  expect(stow(screen("s3"))).toBeNull(); // 다 닿은 화면
  expect(held()).toEqual([["둘째 글"], ["첫 글"]]);
  stow(screen("s2", mine("a", "둘째 글을 더 씀"))); // 같은 화면에서 이어 쓴 글
  expect(held()).toEqual([["둘째 글을 더 씀"], ["첫 글"]]);
  drop("r1", "s2");
  expect(held()).toEqual([["첫 글"]]);
});
it("지금 여는 문서에 그대로 있는 칸만 빠진다", () => {
  stow(screen("s1", mine("a", "닿은 글"), mine("b", "닿지 않은 글"), mine("없어진 칸", "글")));
  shown(docOf([cellOf("a", [para("s4:a:0", "닿은 글")]), cellOf("b", [para("s4:b:0", "저장된 글")])]));
  expect(held()).toEqual([["닿지 않은 글", "글"]]);
});
it("남아 있는 동안 창 닫기를 붙잡고, 비면 붙잡지 않는다", () => {
  expect(closing()).toBe(false);
  stow(screen("s1", mine("a", "글")));
  expect(closing()).toBe(true);
  drop("r1", "s1");
  expect(closing()).toBe(false);
});
it("떠나며 보낸 글이 닿을 때까지, 그래도 상한까지만 기다린다", async () => {
  let arrive = () => {};
  sending("r1", new Promise<void>((r) => (arrive = r)));
  let waited = false;
  const w = sent("r1", 5_000).then(() => (waited = true));
  await new Promise((r) => setTimeout(r, 10));
  expect(waited).toBe(false);
  arrive();
  await w;
  sending("r1", new Promise(() => {}));
  await sent("r1", 5);
});
