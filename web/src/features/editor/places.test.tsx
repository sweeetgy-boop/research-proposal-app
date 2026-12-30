/** 자리로 바로 가기(`?at=`)와 합쳐진 표 칸 — 자료는 모두 지어낸 것이다 */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router";
import { mockFetch, renderWithProviders } from "@/test/utils";
import { type Block, type EditDoc, loadPictures } from "./api";
import { EditorLink } from "./EditorLink";
import EditorScreen from "./EditorScreen";
import { mergedIn } from "./model";
import { editorPath, placeOf } from "./places";
import { StaticBlocks } from "./StaticBlocks";
import { cellOf, docOf, para } from "./testing";

const doc = (over: Partial<EditDoc> = {}) =>
  docOf(
    [
      cellOf("s1", [para("t", "첫 절")], { title: "절 제목" }),
      cellOf("s1.0", [para("b0", "앞 문단"), para("b1", "찾는 문단")], { title: "첫 글", places: { p7: "b0", p8: "b1" } }),
      cellOf("s2.0", [para("b2", "뒤 글")], { title: "둘째 글" }),
      cellOf("f1", [para("b3", "그림 자리")], { title: "그림 칸", state: "fixed", reason: "그림은 바꿀 수 없습니다." }),
    ],
    over,
  );
const Where = () => {
  const { search, state } = useLocation();
  return <output data-testid="where">{JSON.stringify({ search, state })}</output>;
};
function open(at: string, over: Partial<EditDoc> = {}) {
  mockFetch({ "/v1/editor/r1": () => doc(over) });
  return renderWithProviders(<><EditorScreen /><Where /></>, { route: { pathname: "/editor/r1", search: at, state: { from: "/x" } } as never, path: "/editor/:docRef" });
}
const scrolled = vi.fn();
beforeAll(() => {
  Object.assign(Range.prototype, { getClientRects: () => [], getBoundingClientRect: () => new DOMRect() });
  Element.prototype.scrollIntoView = function (this: Element) { scrolled(this.closest("[data-cell]")?.getAttribute("data-cell"), this.textContent); };
});
beforeEach(() => scrolled.mockClear());
afterEach(cleanup);
const where = () => JSON.parse(screen.getByTestId("where").textContent!) as { search: string; state: unknown };

it("칸 이름 → 문단 → 그 이름으로 시작하는 첫 칸의 차례로 찾고, 없으면 없다고 한다", () => {
  expect(placeOf(doc(), "s1")).toEqual({ key: "s1" });
  expect(placeOf(doc(), "p8")).toEqual({ key: "s1.0", block: "b1" });
  expect(placeOf(doc(), "s2")).toEqual({ key: "s2.0" });
  for (const none of ["s", "s9", "toString", ""]) expect(placeOf(doc(), none)).toBeNull();
  expect(editorPath("d-1", "s1.0")).toBe("/editor/d-1?at=s1.0");
  expect(editorPath("d-1")).toBe("/editor/d-1");
});

it("문단으로 가면 그 문단에 커서가 놓이고, 주소에서는 지우되 돌아갈 곳은 남긴다", async () => {
  open("?at=p8");
  const box = await screen.findByRole("textbox", { name: "첫 글" });
  await waitFor(() => expect(box).toHaveFocus());
  expect(scrolled.mock.calls).toEqual([["s1.0", "찾는 문단"]]);
  await waitFor(() => expect(where()).toEqual({ search: "", state: { from: "/x" } }));
  expect(screen.queryByText(/찾는 자리가 없어졌습니다/)).toBeNull();
});

it("고칠 수 없는 칸은 칸에 초점을 둔다", async () => {
  open("?at=f1");
  await waitFor(() => expect(document.activeElement).toHaveAttribute("data-cell", "f1"));
  expect(scrolled.mock.calls[0]![0]).toBe("f1");
});

it("볼 수만 있는 문서에서도 그 칸으로 간다", async () => {
  open("?at=p8", { editable: false, reason: "쓰는 중입니다." });
  await waitFor(() => expect(document.activeElement).toHaveAttribute("data-cell", "s1.0"));
});

it("없어진 자리면 맨 위에서 열고 한 줄로 알린다", async () => {
  open("?at=gone");
  expect(await screen.findByText(/찾는 자리가 없어졌습니다/)).toBeVisible();
  expect(scrolled).not.toHaveBeenCalled();
  await waitFor(() => expect(where().search).toBe(""));
});

it("단추는 자리와 이름을 싣는다", async () => {
  mockFetch({ "/healthz": { status: "ok", features: { editor: true } } });
  renderWithProviders(<EditorLink docRef="d-1" at="p8" label="고치기 — 찾는 문단">고치기</EditorLink>);
  expect(await screen.findByRole("link", { name: "고치기 — 찾는 문단" })).toHaveAttribute("href", "/editor/d-1?at=p8");
});

it("그림은 그 종류의 주소에서 받고, 모르는 종류면 설명만 보인다", async () => {
  const figure: Block = { kind: "figure", id: "g:f1", source: "figure", caption: "추이", figure_id: "a b" };
  const of = async (kind: string) => [...(await loadPictures(docOf([cellOf("f1", [figure])], { kind, version: 4 }))).values()];
  expect(await of("final_report")).toEqual([{ urls: ["/v1/final-reports/r1/images/a%20b"], caption: "추이" }]);
  expect(await of("proposal")).toEqual([{ urls: ["/v1/runs/r1/figures/a%20b/image?version=4"], caption: "추이" }]);
  expect(await of("other")).toEqual([{ urls: [], caption: "추이" }]);
});

it("채워야 할 빈 문단은 비어 있어도 까닭을 보인다", async () => {
  mockFetch({ "/v1/editor/r1": () => docOf([cellOf("a", [{ kind: "paragraph", id: "b0", runs: [], mark: "확인 필요" }, { kind: "paragraph", id: "b1", runs: [{ text: "글", bold: false }], mark: "[1]" }], { title: "글 칸" })]) });
  renderWithProviders(<EditorScreen />, { route: "/editor/r1", path: "/editor/:docRef" });
  const box = await screen.findByRole("textbox", { name: "글 칸" });
  expect([...box.querySelectorAll("p")].map((x) => x.dataset.mark)).toEqual(["확인 필요", "[1]"]);
});

describe("합쳐진 표 칸", () => {
  const table: Block = {
    kind: "table", id: "t", fixed_rows: true, max_rows: 2, columns: [{ key: "a", title: "" }, { key: "b", title: "" }],
    rows: [{ key: "r0", title: "", cells: { a: "머리", b: "" } }, { key: "r1", title: "", cells: { a: "가", b: "나" } }],
  };
  const spans = [{ row: 0, col: 0, rows: 1, cols: 2 }];
  it("왼쪽 위만 그리고 가려진 자리는 그리지 않는다", () => {
    expect([...mergedIn(spans)]).toEqual([["0,0", { rowSpan: 1, colSpan: 2 }], ["0,1", null]]);
    const { container } = render(<StaticBlocks cell={cellOf("t1", [table], { state: "fixed", spans })} />);
    expect([...container.querySelectorAll("td")].map((c) => [c.textContent, c.colSpan])).toEqual([["머리", 2], ["가", 1], ["나", 1]]);
  });
  it("고칠 수 있는 표에서도 같고, 고치면 가려진 자리의 값은 그대로다", async () => {
    const net = mockFetch({ "/v1/editor/r1/working": () => ({ version: 3, rev: 1, saved: true, id_map: {}, notices: [] }), "/v1/editor/r1": () => docOf([cellOf("t1", [table], { title: "표", shape: "table", spans, allow: { blocks: ["table"], bold: false, max_blocks: 1, max_chars: 100 } })]) });
    renderWithProviders(<EditorScreen />, { route: "/editor/r1", path: "/editor/:docRef" });
    const boxes = await screen.findAllByRole("textbox");
    expect(boxes).toHaveLength(3);
    fireEvent.change(boxes[1]!, { target: { value: "고친 값" } });
    await waitFor(() => expect(net.calls.some((c) => c.init?.method === "PUT")).toBe(true), { timeout: 4000 });
    expect(String(net.calls.find((c) => c.init?.method === "PUT")!.init!.body)).toContain('"cells":{"a":"고친 값","b":"나"}');
  });
});
