/** 보고서 [내용 넣기·고치기] — 선택 칸·표 (ADR 0114). 자료는 모두 지어낸 것이다.
 *  시험 표 `tests/fixtures/reports/edit_cases.json` 은 파이썬 시험(`tests/domain/test_report_edit_rules.py`)이 함께 읽는다 —
 *  화면이 만드는 값(`cases.want`)이 서버 서식 규칙을 지나도 그대로이고, 서버가 받는 경계 값(`accepted`)은 화면도 받고,
 *  화면이 빈칸으로 보이는 값(`rejected`)은 서버도 받지 않는다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import table from "../../../../tests/fixtures/reports/edit_cases.json";
import { editable, type ReportSection, type UploadView } from "./api";
import {
  cellRows,
  changedKeys,
  grouped,
  isEmpty,
  isLongCell,
  load,
  longRows,
  MAX_CELL_CHARS,
  MAX_LINES,
  MAX_TABLE_ROWS,
  problemsOf,
  rowLimit,
  shownRows,
  tidy,
  touched,
  valueOf,
  valuesFrom,
  type EditorState,
} from "./model";
import ReportPanel from "./ReportPanel";

const SECTIONS = table.sections as ReportSection[];
const byKey = (key: string) => SECTIONS.find((s) => s.key === key)!;
const PID = "p-aaaaaaaaaaaa";
const RID = "d-dddddddddddd";
const VALUES = {
  pick_one: ["beta"],
  pick_many: ["alpha", "gamma"],
  line: "지어낸 한 줄",
  paras: ["첫 문단", "둘째 문단"],
  grid: [{ name: "지어낸 이름 하나", memo: "지어낸 비고" }, { name: "지어낸 이름 둘" }],
  fixed: [{}, { name: "지어낸 둘째" }],
};
const DOC = { id: RID, version: 3, title: "지어낸 완료 보고서", form_id: "bylaw_annex06", content: { report_phase: "final", values: VALUES } };
const FORMS = { forms: [{ id: "bylaw_annex06", sections: SECTIONS }] };

/** 시험 표의 화면 값 → 편집 상태 */
function stateOf(key: string, value: unknown): EditorState {
  const s = byKey(key);
  const state = load(SECTIONS, {}).state;
  if (s.kind === "choice") state.choices[key] = value as string[];
  else if (s.kind === "table") state.tables[key] = value as Record<string, string>[];
  else state.texts[key] = value as string;
  return state;
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("값의 꼴 — 서버 서식 규칙과 같은 시험 표", () => {
  it("화면의 상한은 서버 값이다", () => {
    expect({ max_table_rows: MAX_TABLE_ROWS, max_cell_chars: MAX_CELL_CHARS, max_lines: MAX_LINES }).toEqual(table.limits);
    expect(rowLimit(byKey("grid"))).toBe(table.limits.max_table_rows);
    expect(rowLimit(byKey("fixed"))).toBe(3); // 정해진 행은 그 수만큼
  });

  it.each(table.cases)("화면 값 → 서식 값: $name", (c) => {
    const s = byKey(c.key);
    expect(valueOf(s, stateOf(c.key, c.state))).toEqual(c.want);
    // 그 값을 다시 읽어 그대로 내면 같은 값이다(왕복)
    const again = load(SECTIONS, { [c.key]: c.want });
    expect(again.misfit).toEqual({});
    expect(valueOf(s, again.state)).toEqual(c.want);
  });

  it.each(table.accepted)("서버가 받는 경계 값은 화면도 받는다: $name", (c) => {
    const s = byKey(c.key);
    const got = load(SECTIONS, { [c.key]: c.stored });
    expect(got.misfit).toEqual({}); // '안 맞음'으로 읽지 않는다
    const shown = s.kind === "choice" ? got.state.choices[c.key] : s.kind === "table" ? got.state.tables[c.key] : got.state.texts[c.key];
    expect(shown).toEqual(c.shown);
    // 손대지 않으면 저장된 값 그대로 보낸다(서버가 맞춘 꼴로 바꿔 쓰지도 않는다)
    expect(valuesFrom(SECTIONS, got.state, got, { [c.key]: c.stored })).toEqual({ [c.key]: c.stored });
  });

  it("줄 수·문단 수 상한은 서버처럼 센다 — 끝의 빈 행은 떼고, 문단은 400개까지", () => {
    const rows = Array.from({ length: MAX_TABLE_ROWS }, (_, n) => ({ name: `지어낸 줄 ${n}` }));
    expect(load(SECTIONS, { grid: [...rows, {}, null] }).misfit).toEqual({}); // 상한 + 끝의 빈 행
    expect(load(SECTIONS, { grid: [...rows, { name: "하나 더" }] }).misfit).toEqual({ grid: true });
    const paras = Array.from({ length: MAX_LINES }, (_, n) => `지어낸 문단 ${n}`);
    expect(load(SECTIONS, { paras }).misfit).toEqual({});
    expect(load(SECTIONS, { paras: [...paras, "하나 더"] }).misfit).toEqual({ paras: true });
  });

  it.each(table.rejected)("서버가 받지 않는 값은 빈칸 + 안내: $name", (c) => {
    const s = byKey(c.key);
    const got = load(SECTIONS, { [c.key]: c.stored });
    expect(got.misfit).toEqual({ [c.key]: true });
    expect(isEmpty(s, got.state)).toBe(true);
    // 손대지 않으면 그 값도 그대로 보낸다 — 화면이 못 읽었다고 조용히 비우지 않는다
    expect(valuesFrom(SECTIONS, got.state, got, { [c.key]: c.stored })).toEqual({ [c.key]: c.stored });
    expect(changedKeys(SECTIONS, got.state, got)).toEqual([]);
    // 서식이 붙은 문서가 거절되면 어느 칸 때문인지 짚는다 — 서식 없이 붙인 문서에서는 짚지 않는다(서버가 바뀌지 않은 값을 거절하지 않는다)
    expect(problemsOf(SECTIONS, got.state, got).map((p) => p.title)).toEqual([s.title]);
    expect(problemsOf(SECTIONS, got.state, got, {}, false)).toEqual([]);
    // [이 칸 비우기]를 고르면 빈칸으로 보낸다
    const cleared = valuesFrom(SECTIONS, got.state, got, { [c.key]: c.stored }, { [c.key]: true });
    expect(cleared[c.key]).toEqual(s.kind === "text" ? "" : []);
    expect(problemsOf(SECTIONS, got.state, got, { [c.key]: true })).toEqual([]);
  });

  it("손대지 않으면 저장된 값 그대로 — 화면에 없는 칸과 서버가 받는 다른 꼴도 건드리지 않는다", () => {
    const old = {
      ...VALUES,
      pick_one: "beta", // 하나짜리 글 — 서버가 받는 꼴
      fixed: { second: { name: "지어낸 둘째" } }, // {행 key: 행} — 서버가 받는 꼴
      line: 12,
      paras: ["첫 문단", null],
      elsewhere: { free: ["화면에 없는 칸"] },
    };
    const got = load(SECTIONS, old);
    expect(got.misfit).toEqual({});
    expect(got.state.choices.pick_one).toEqual(["beta"]);
    expect(got.state.tables.fixed).toEqual([{}, { name: "지어낸 둘째" }]);
    expect(got.state.texts.line).toBe("12");
    expect(valuesFrom(SECTIONS, got.state, got, old)).toEqual(old);
    // 한 칸만 고치면 그 칸만 바뀐다
    const edited = { ...got.state, choices: { ...got.state.choices, pick_many: ["beta"] } };
    expect(valuesFrom(SECTIONS, edited, got, old)).toEqual({ ...old, pick_many: ["beta"] });
    expect(changedKeys(SECTIONS, edited, got)).toEqual(["pick_many"]);
    // 최신 값 위에 얹기 — 내가 고친 칸만 내 값, 나머지는 최신 값(버전 충돌 뒤)
    const latest = { ...old, line: "다른 창에서 고친 줄", pick_many: ["gamma"], paras: ["다른 창의 문단"] };
    expect(valuesFrom(SECTIONS, edited, got, latest)).toEqual({ ...latest, pick_many: ["beta"] });
  });

  it("5,000자를 넘는 칸 — 표는 줄 번호로, 글자 단위로 센다(고친 표·글 칸만 문제로 짚는다)", () => {
    const long = "가".repeat(MAX_CELL_CHARS + 1);
    expect(isLongCell("가".repeat(MAX_CELL_CHARS))).toBe(false);
    expect(isLongCell(`  ${"가".repeat(MAX_CELL_CHARS)}  `)).toBe(false); // 앞뒤 공백은 떼고 센다
    expect(isLongCell(long)).toBe(true);
    expect(isLongCell("😀".repeat(MAX_CELL_CHARS))).toBe(false); // 글자 단위(서버와 같다)
    expect(longRows([{ name: "가" }, { memo: long }, {}, { name: long }])).toEqual([1, 3]);
    const got = load(SECTIONS, { ...VALUES, grid: [{ name: "가" }, { memo: long }] });
    expect(got.misfit).toEqual({}); // 올린 파일의 긴 칸은 그대로 읽는다
    expect(problemsOf(SECTIONS, got.state, got)).toEqual([]); // 그 표를 고치지 않으면 저장을 막지 않는다
    const edited = { ...got.state, tables: { ...got.state.tables, grid: [...got.state.tables.grid!, { name: "한 줄 더" }] } };
    expect(problemsOf(SECTIONS, edited, got)).toEqual([{ key: "grid", title: "지어낸 늘어나는 표", why: "2번째 줄의 칸이 5,000자를 넘습니다. 줄여 주십시오." }]);
    const text = { ...got.state, texts: { ...got.state.texts, paras: `${"가".repeat(3000)}\n${"나".repeat(2001)}` } };
    expect(problemsOf(SECTIONS, text, got).map((p) => p.key)).toEqual(["paras"]);
    // 서식 없이 붙인 문서 — 다른 까닭(글 칸 5,000자)으로 거절돼도 손대지 않은 안 맞는 칸은 짚지 않는다
    const loose = load(SECTIONS, { ...VALUES, pick_one: ["nope"] });
    const typed = { ...loose.state, texts: { ...loose.state.texts, paras: long } };
    expect(problemsOf(SECTIONS, typed, loose, {}, false).map((p) => p.key)).toEqual(["paras"]);
    expect(problemsOf(SECTIONS, typed, loose, {}, true).map((p) => p.key)).toEqual(["pick_one", "paras"]);
  });

  it("보내기 전에 빈 줄을 접는다 — 화면의 줄 번호가 서버가 세는 줄 번호와 같다(정해진 행은 자리를 지킨다)", () => {
    const long = "가".repeat(MAX_CELL_CHARS + 1);
    const got = load(SECTIONS, VALUES);
    const rows: Record<string, Record<string, string>[]> = { grid: [{ name: " 가 " }, {}, { memo: "  " }, { memo: long }], fixed: [{}, { name: long }, {}] };
    const state = { ...got.state, tables: rows };
    // 접기 전: 화면은 4번째 줄, 서버(빈 줄을 뺀 값)는 2번째 줄 — 어긋난다
    expect(problemsOf(SECTIONS, state, got)[0]?.why).toBe("4번째 줄의 칸이 5,000자를 넘습니다. 줄여 주십시오.");
    expect((valueOf(byKey("grid"), state) as unknown[]).length).toBe(2);
    const now = tidy(SECTIONS, state);
    expect(now.tables.grid).toEqual([{ name: " 가 " }, { memo: long }]); // 칸의 글은 그대로, 빈 줄만 뺀다
    expect(now.tables.fixed).toEqual(state.tables.fixed); // 정해진 행은 그대로
    expect(valueOf(byKey("grid"), now)).toEqual(valueOf(byKey("grid"), state)); // 보내는 값은 같다
    expect(problemsOf(SECTIONS, now, got).map((p) => p.why)).toEqual([
      "2번째 줄의 칸이 5,000자를 넘습니다. 줄여 주십시오.",
      "2번째 줄(지어낸 둘째 행)의 칸이 5,000자를 넘습니다. 줄여 주십시오.",
    ]);
    expect(tidy(SECTIONS, got.state)).toEqual(got.state); // 접을 것이 없으면 그대로
  });

  it("빈 줄을 더했다 지우거나 공백만 친 것은 고친 것이 아니다", () => {
    const first = load(SECTIONS, VALUES).state;
    const grid = byKey("grid");
    expect(touched(grid, { ...first, tables: { ...first.tables, grid: [...first.tables.grid!, {}, { memo: "  " }] } }, first)).toBe(false);
    expect(touched(grid, { ...first, tables: { ...first.tables, grid: [...first.tables.grid!, { memo: "가" }] } }, first)).toBe(true);
    expect(touched(byKey("pick_many"), { ...first, choices: { ...first.choices, pick_many: ["gamma", "alpha"] } }, first)).toBe(false);
  });

  it("정해진 행은 늘 그 행 수만큼 그리고, 묶음은 서식 순서로 이웃끼리, 긴 칸은 여러 줄", () => {
    expect(shownRows(byKey("fixed"), [{ name: "가" }])).toEqual([{ name: "가" }, {}, {}]);
    expect(shownRows(byKey("grid"), [{ name: "가" }])).toEqual([{ name: "가" }]);
    expect(grouped(SECTIONS).map((g) => [g.name, g.items.map((s) => s.key)])).toEqual([
      ["지어낸 묶음 가", ["pick_one", "pick_many", "line"]],
      ["지어낸 묶음 나", ["paras", "grid", "fixed"]],
    ]);
    // 실제 서식처럼 같은 묶음 이름이 떨어져 다시 나오면 합치지 않는다 — 서식 순서를 지킨다
    const split = [byKey("line"), byKey("paras"), { ...byKey("pick_one"), key: "late", group: "지어낸 묶음 가" }, { ...byKey("grid"), key: "none", group: "" }];
    expect(grouped(split).map((g) => [g.name, g.items.map((s) => s.key)])).toEqual([
      ["지어낸 묶음 가", ["line"]],
      ["지어낸 묶음 나", ["paras"]],
      ["지어낸 묶음 가", ["late"]],
      ["", ["none"]],
    ]);
    expect(cellRows("짧은 글")).toBe(1);
    expect(cellRows("첫 줄\n둘째 줄")).toBe(2);
    expect(cellRows("가".repeat(1000))).toBe(6);
  });

  it("서명·확정 칸(blank)과 그릴 것이 없는 칸은 화면에 없다", () => {
    const base = { key: "k", title: "지어낸 칸", group: "" };
    expect(editable({ ...base, kind: "blank" })).toBe(false);
    expect(editable({ ...base, kind: "choice" })).toBe(false); // 선택지 없는 옛 응답
    expect(editable({ ...base, kind: "table", columns: [] })).toBe(false);
    expect(SECTIONS.every(editable)).toBe(true);
  });
});

function open(doc: unknown = DOC, extra: Record<string, unknown> = {}) {
  const f = mockFetch({
    [`/v1/docs/${RID}`]: (init?: RequestInit) => {
      if (init?.method !== "PUT") return { doc };
      const body = JSON.parse(String(init.body)) as { content: unknown };
      return { doc: { ...(doc as object), version: 4, content: body.content }, saved: true };
    },
    "/v1/forms": FORMS,
    ...extra,
  });
  const view = renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
  return { ...f, ...view };
}
async function editor() {
  await userEvent.click(await screen.findByRole("button", { name: /내용 넣기·고치기/ }));
  return screen.findByRole("group", { name: "지어낸 완료 보고서 내용" });
}
const puts = (calls: { url: string; init?: RequestInit }[]) => calls.filter((c) => c.init?.method === "PUT");
const sent = (calls: { url: string; init?: RequestInit }[]) => JSON.parse(String(puts(calls)[0]?.init?.body)) as { base_version: number; content: { values: Record<string, unknown> } };

describe("내용 화면 — 선택 칸", () => {
  it("저장된 선택이 그대로 뜨고, 하나 고르기·고르지 않음으로 되돌리기·여럿 고르기를 [저장]에서 한 번 보낸다 (axe 0)", async () => {
    const f = open();
    const ed = await editor();
    // 서식 순서대로, 묶음 머리글과 함께
    expect(within(ed).getAllByRole("heading").map((h) => h.textContent)).toEqual(["지어낸 묶음 가", "지어낸 묶음 나"]);
    const one = within(ed).getByRole("group", { name: "지어낸 하나 고르기" });
    expect(within(one).getAllByRole("radio").map((r) => r.parentElement?.textContent)).toEqual(["지어낸 선택지 가", "지어낸 선택지 나", "지어낸 선택지 다", "고르지 않음"]);
    expect(within(one).getByRole("radio", { name: "지어낸 선택지 나" })).toBeChecked();
    const many = within(ed).getByRole("group", { name: /지어낸 여럿 고르기/ });
    expect(within(many).getByRole("checkbox", { name: "지어낸 선택지 가" })).toBeChecked();
    expect(within(many).getByRole("checkbox", { name: "지어낸 선택지 나" })).not.toBeChecked();
    expect(within(many).getByRole("checkbox", { name: "지어낸 선택지 다" })).toBeChecked();
    expect(within(many).queryByRole("radio")).toBeNull();
    await expectNoA11yViolations(f.container);

    await userEvent.click(within(one).getByRole("radio", { name: "지어낸 선택지 다" }));
    expect(within(one).getByRole("radio", { name: "지어낸 선택지 나" })).not.toBeChecked();
    await userEvent.click(within(one).getByRole("radio", { name: "고르지 않음" })); // 되돌릴 길
    expect(within(one).getByRole("radio", { name: "지어낸 선택지 다" })).not.toBeChecked();
    await userEvent.click(within(many).getByRole("checkbox", { name: "지어낸 선택지 다" })); // 끔
    await userEvent.click(within(many).getByRole("checkbox", { name: "지어낸 선택지 나" })); // 켬
    expect(puts(f.calls)).toHaveLength(0); // 고르는 동안 저장하지 않는다
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ base_version: 3, content: { report_phase: "final", values: { ...VALUES, pick_one: [], pick_many: ["alpha", "beta"] } } });
  });
});

describe("내용 화면 — 표", () => {
  it("줄마다 카드로 뜨고 칸 고치기·줄 더하기·줄 지우기, 정해진 행은 그 행만 — 서식 꼴로 한 번 보낸다", async () => {
    const f = open();
    const ed = await editor();
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    const rows = () => within(grid).getAllByRole("group");
    expect(rows().map((r) => r.getAttribute("aria-label"))).toEqual(["지어낸 늘어나는 표 1번째 줄", "지어낸 늘어나는 표 2번째 줄"]);
    expect(within(rows()[0]!).getByLabelText("지어낸 이름 열")).toHaveValue("지어낸 이름 하나");
    expect(within(rows()[0]!).getByLabelText("지어낸 비고 열")).toHaveValue("지어낸 비고");
    expect(within(rows()[1]!).getByLabelText("지어낸 비고 열")).toHaveValue("");
    // 좁은 화면: 표(<table>)가 아니라 줄마다 카드 — 칸은 한 줄에 하나씩 쌓이고 넓어지면 나란히
    expect(ed.querySelector("table")).toBeNull();
    expect(rows()[0]!.className).toMatch(/(^| )grid-cols-1( |$)/);
    expect(rows()[0]!.className).toContain("sm:grid-cols-2");

    // 한 자씩 쳐도 저장하지 않는다
    await userEvent.type(within(rows()[1]!).getByLabelText("지어낸 비고 열"), "둘째 비고");
    await userEvent.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 줄 더하기" }));
    expect(rows()).toHaveLength(3);
    await userEvent.type(within(rows()[2]!).getByLabelText("지어낸 이름 열"), " 지어낸 이름 셋 ");
    await userEvent.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 줄 더하기" })); // 빈 줄은 없는 것
    await userEvent.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 1번째 줄 지우기" }));
    expect(rows()).toHaveLength(3);
    expect(within(rows()[0]!).getByLabelText("지어낸 이름 열")).toHaveValue("지어낸 이름 둘");

    const fixed = within(ed).getByRole("group", { name: "지어낸 정해진 행 표" });
    const fixedRows = within(fixed).getAllByRole("group");
    expect(fixedRows.map((r) => r.getAttribute("aria-label"))).toEqual(["지어낸 정해진 행 표 지어낸 첫째 행", "지어낸 정해진 행 표 지어낸 둘째 행", "지어낸 정해진 행 표 지어낸 셋째 행"]);
    expect(within(fixed).queryByRole("button")).toBeNull(); // 더하기·지우기 없음
    expect(within(fixedRows[1]!).getByLabelText("지어낸 이름 열")).toHaveValue("지어낸 둘째");
    await userEvent.type(within(fixedRows[2]!).getByLabelText("지어낸 비고 열"), "셋째 비고");
    await userEvent.clear(within(fixedRows[1]!).getByLabelText("지어낸 이름 열"));

    expect(puts(f.calls)).toHaveLength(0);
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls).content.values).toEqual({
      ...VALUES,
      grid: [{ name: "지어낸 이름 둘", memo: "둘째 비고" }, { name: "지어낸 이름 셋" }],
      fixed: [{}, {}, { memo: "셋째 비고" }], // 정해진 행은 자리를 지킨다
    });
  });

  it("줄 수 상한에서 [줄 더하기]가 멈추고 알린다, 칸 글자 수 상한은 서버 값", async () => {
    const many = Array.from({ length: MAX_TABLE_ROWS - 1 }, (_, n) => ({ name: `지어낸 줄 ${n + 1}` }));
    open({ ...DOC, content: { report_phase: "final", values: { grid: many } } });
    const ed = await editor();
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    const add = within(grid).getByText("줄 더하기"); // 200줄에서 역할로 찾기는 느리다 — 글자로 찾고 역할·이름은 따로 본다
    expect(add).toHaveRole("button");
    expect(add).toHaveAccessibleName("지어낸 늘어나는 표 줄 더하기");
    expect(add).toBeEnabled();
    expect(within(grid).queryByText(/줄까지입니다/)).toBeNull();
    await userEvent.click(add);
    const lines = within(grid).getAllByRole("group"); // 한 번 찾은 줄을 다시 쓴다
    expect(lines).toHaveLength(MAX_TABLE_ROWS);
    expect(add).toBeDisabled();
    expect(within(grid).getByText(`표 하나는 ${MAX_TABLE_ROWS}줄까지입니다.`)).toBeInTheDocument();
    expect(within(lines[0]!).getByLabelText("지어낸 이름 열")).toHaveAttribute("maxlength", String(MAX_CELL_CHARS));
    await userEvent.click(within(lines[0]!).getByRole("button", { name: "지어낸 늘어나는 표 1번째 줄 지우기" }));
    expect(add).toBeEnabled();
  });
});

describe("내용 화면 — 저장", () => {
  it("손대지 않고 [저장]하면 읽어 들인 값을 그대로 보낸다(왕복 불변)", async () => {
    const f = open();
    const ed = await editor();
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ base_version: 3, content: DOC.content });
  });

  it("서식과 맞지 않는 저장 값은 빈칸 + 안내로 보이고, 손대지 않으면 그대로 보낸다 — 거절되면 어느 칸인지 짚고 고치거나 비우게 한다", async () => {
    const stored = { ...VALUES, pick_one: ["nope"], grid: "지어낸 옛 글", fixed: [{ nope: "x" }] };
    const doc = { ...DOC, content: { report_phase: "final", values: stored } };
    // 서식이 붙은 보고서의 서버처럼 — 맞지 않는 값이 남아 있으면 받지 않는다
    const f = mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { doc };
        const body = JSON.parse(String(init.body)) as { content: { values: Record<string, unknown> } };
        if (JSON.stringify(body.content.values.grid) === JSON.stringify("지어낸 옛 글")) return problem(422, "지어낸 보고서 서식 — '지어낸 늘어나는 표' 항목의 값을 확인해 주십시오.");
        return { doc: { ...doc, version: 4, content: body.content }, saved: true };
      },
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    const one = within(ed).getByRole("group", { name: "지어낸 하나 고르기" });
    expect(within(one).getByRole("radio", { name: "고르지 않음" })).toBeChecked();
    expect(one).toHaveAccessibleDescription(/저장된 값이 서식과 맞지 않아 비워 보입니다. 손대지 않으면 저장된 값을 그대로 둡니다/);
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    expect(within(grid).getByText("적힌 줄이 없습니다.")).toBeInTheDocument();
    expect(grid).toHaveAccessibleDescription(/이 칸을 고치면 지금 보이는 대로 바뀝니다/);
    // 맞는 칸에는 안내도 비우기 단추도 없다
    expect(within(ed).getByRole("group", { name: /지어낸 여럿 고르기/ })).not.toHaveAccessibleDescription();
    expect(within(ed).getAllByRole("button", { name: /이 칸 비우기$/ })).toHaveLength(3);

    // 다른 칸만 고쳐 저장 — 맞지 않는 칸도 손대지 않았으니 저장된 값 그대로 보낸다(조용히 비우지 않는다)
    await userEvent.type(within(ed).getByLabelText("지어낸 한 줄 칸"), " 고침");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls).content.values).toEqual({ ...stored, line: "지어낸 한 줄 고침" });
    // 서버가 받지 않았다 — 어느 칸 때문인지 화면이 짚는다(서버 문구는 한 칸만 알린다)
    const problems = await within(ed).findByTestId("report-edit-problems");
    expect(within(problems).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "'지어낸 하나 고르기' — 저장된 값이 서식과 맞지 않습니다. 이 칸을 고치거나 [이 칸 비우기]를 누른 뒤 다시 저장해 주십시오.",
      "'지어낸 늘어나는 표' — 저장된 값이 서식과 맞지 않습니다. 이 칸을 고치거나 [이 칸 비우기]를 누른 뒤 다시 저장해 주십시오.",
      "'지어낸 정해진 행 표' — 저장된 값이 서식과 맞지 않습니다. 이 칸을 고치거나 [이 칸 비우기]를 누른 뒤 다시 저장해 주십시오.",
    ]);
    expect(within(ed).getByText(/'지어낸 늘어나는 표' 항목의 값을 확인해 주십시오/)).toBeInTheDocument();

    // 고치면(선택) 그 칸이 목록에서 빠지고, 비우기를 고르면 "저장하면 비워집니다"
    await userEvent.click(within(one).getByRole("radio", { name: "지어낸 선택지 가" }));
    expect(one).not.toHaveAccessibleDescription();
    expect(within(ed).queryByRole("button", { name: /^지어낸 하나 고르기 (이 칸 비우기|그대로 두기)$/ })).toBeNull(); // 이미 고친 칸에는 비우기 단추가 없다
    expect(within(ed).getAllByRole("button", { name: /이 칸 비우기$/ })).toHaveLength(2);
    expect(within(problems).getAllByRole("listitem")).toHaveLength(2);
    await userEvent.click(within(ed).getByRole("button", { name: "지어낸 늘어나는 표 이 칸 비우기" }));
    expect(grid).toHaveAccessibleDescription("저장하면 이 칸은 비워집니다.");
    await userEvent.click(within(ed).getByRole("button", { name: "지어낸 늘어나는 표 그대로 두기" })); // 되돌릴 수 있다
    expect(grid).toHaveAccessibleDescription(/저장된 값이 서식과 맞지 않아 비워 보입니다/);
    await userEvent.click(within(ed).getByRole("button", { name: "지어낸 늘어나는 표 이 칸 비우기" }));
    await userEvent.click(within(ed).getByRole("button", { name: "지어낸 정해진 행 표 이 칸 비우기" }));
    expect(within(ed).queryByTestId("report-edit-problems")).toBeNull();
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(2));
    const second = JSON.parse(String(puts(f.calls)[1]?.init?.body)) as { content: { values: Record<string, unknown> } };
    expect(second.content.values).toEqual({ ...VALUES, line: "지어낸 한 줄 고침", pick_one: ["alpha"], grid: [], fixed: [] });
  });

  it("버전 충돌(409) — 최신 내용을 다시 읽어 내가 고친 칸만 얹어 다시 저장한다(고친 것이 사라지지 않는다)", async () => {
    // 다른 창이 먼저 저장했다: 버전 4, 한 줄 칸과 여럿 고르기가 바뀌어 있다
    const latest = { ...DOC, version: 4, content: { report_phase: "final", values: { ...VALUES, line: "다른 창에서 고친 줄", pick_many: ["gamma"] } } };
    let gets = 0;
    const f = mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { doc: gets++ === 0 ? DOC : latest };
        const body = JSON.parse(String(init.body)) as { base_version: number; content: unknown };
        if (body.base_version !== 4) return problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 고쳐 주십시오.");
        return { doc: { ...latest, version: 5, content: body.content }, saved: true };
      },
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    const one = within(ed).getByRole("group", { name: "지어낸 하나 고르기" });
    await userEvent.click(within(one).getByRole("radio", { name: "지어낸 선택지 가" }));
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    await userEvent.type(within(within(grid).getAllByRole("group")[1]!).getByLabelText("지어낸 비고 열"), "내가 고친 비고");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    expect(await within(ed).findByText(/다른 창에서 먼저 저장했습니다/)).toBeInTheDocument();
    expect(puts(f.calls)).toHaveLength(1);
    expect(within(one).getByRole("radio", { name: "지어낸 선택지 가" })).toBeChecked(); // 고친 것이 남아 있다
    expect(within(ed).queryByTestId("report-edit-problems")).toBeNull(); // 칸의 문제가 아니다
    const conflict = within(ed).getByRole("group", { name: "저장 충돌" });
    expect(conflict).toHaveTextContent("내가 고친 칸 2개만 최신 내용 위에 얹어 다시 저장할 수 있습니다.");
    expect(conflict).toHaveTextContent("다른 창에서 같은 칸을 고쳤다면 내 값으로 바뀝니다(표는 표 전체가 한 칸입니다).");
    expect(within(conflict).getByTestId("report-edit-mine")).toHaveTextContent("내가 고친 칸: '지어낸 하나 고르기' · '지어낸 늘어나는 표'");
    await userEvent.click(within(conflict).getByRole("button", { name: "최신 내용에 내 고침을 얹어 다시 저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(2));
    const second = JSON.parse(String(puts(f.calls)[1]?.init?.body)) as { base_version: number; content: { values: Record<string, unknown> } };
    expect(second.base_version).toBe(4); // 다시 읽은 최신 버전
    expect(second.content.values).toEqual({
      ...VALUES,
      line: "다른 창에서 고친 줄", // 내가 손대지 않은 칸은 최신 내용 그대로
      pick_many: ["gamma"],
      pick_one: ["alpha"], // 내가 고친 칸만 얹었다
      grid: [{ name: "지어낸 이름 하나", memo: "지어낸 비고" }, { name: "지어낸 이름 둘", memo: "내가 고친 비고" }],
    });
    await waitFor(() => expect(screen.queryByRole("group", { name: "지어낸 완료 보고서 내용" })).toBeNull()); // 저장되고 닫힌다
  });

  it("버전 충돌일 때는 '확인할 칸' 목록을 보이지 않는다 — 서식과 맞지 않는 칸이 남아 있어도 칸의 문제가 아니다", async () => {
    const doc = { ...DOC, content: { report_phase: "final", values: { ...VALUES, pick_one: ["nope"] } } };
    mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => (init?.method === "PUT" ? problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 고쳐 주십시오.") : { doc }),
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    await userEvent.type(within(ed).getByLabelText("지어낸 한 줄 칸"), " 고침");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    expect(await within(ed).findByRole("group", { name: "저장 충돌" })).toBeInTheDocument();
    expect(within(ed).queryByTestId("report-edit-problems")).toBeNull();
    expect(within(ed).getByTestId("report-edit-mine")).toHaveTextContent("내가 고친 칸: '지어낸 한 줄 칸'");
  });

  it("잠긴 문서의 409 는 저장 충돌이 아니다 — 잠김 안내만 보이고 얹어 저장·확인할 칸은 없다", async () => {
    const doc = { ...DOC, content: { report_phase: "final", values: { ...VALUES, pick_one: ["nope"] } } };
    const locked = () =>
      new Response(JSON.stringify({ type: "about:blank", title: "잠김", status: 409, detail: "더 새 버전에서 만든 문서라 지금은 열 수 없습니다.", code: "doc_locked" }), {
        status: 409,
        headers: { "content-type": "application/problem+json" },
      });
    mockFetch({ [`/v1/docs/${RID}`]: (init?: RequestInit) => (init?.method === "PUT" ? locked() : { doc }), "/v1/forms": FORMS });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    await userEvent.type(within(ed).getByLabelText("지어낸 한 줄 칸"), " 고침");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    expect(await within(ed).findByText(/더 새 버전에서 만든 문서라 지금은 열 수 없습니다/)).toBeInTheDocument();
    expect(within(ed).queryByRole("group", { name: "저장 충돌" })).toBeNull();
    expect(within(ed).queryByRole("button", { name: "최신 내용에 내 고침을 얹어 다시 저장" })).toBeNull();
    expect(within(ed).queryByTestId("report-edit-problems")).toBeNull();
  });

  it("서식 없이 붙인 보고서 — 다른 까닭으로 거절돼도 손대지 않은 안 맞는 칸은 '확인할 칸'에 없다", async () => {
    const doc = { ...DOC, form_id: null, content: { report_phase: "final", values: { ...VALUES, pick_one: ["nope"] } } };
    mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => (init?.method === "PUT" ? problem(422, "보고서 칸 하나는 5,000자까지입니다.") : { doc }),
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    const paras = within(ed).getByLabelText("지어낸 문단 칸");
    await userEvent.click(paras);
    await userEvent.paste("가".repeat(MAX_CELL_CHARS + 1));
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    const problems = await within(ed).findByTestId("report-edit-problems");
    expect(within(problems).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["'지어낸 문단 칸' — 칸 하나는 5,000자까지입니다. 줄여 주십시오."]);
    // 안 맞는 칸의 안내와 비우기 단추는 그대로 있다(거절의 까닭으로 짚지 않을 뿐이다)
    expect(within(ed).getByRole("group", { name: "지어낸 하나 고르기" })).toHaveAccessibleDescription(/저장된 값이 서식과 맞지 않아 비워 보입니다/);
    expect(within(ed).getByRole("button", { name: "지어낸 하나 고르기 이 칸 비우기" })).toBeInTheDocument();
  });

  it("문서가 뒤에서 새로 읽혀도 내가 고친 칸만 보낸다 — 편집을 연 때의 값과 견준다", async () => {
    const f = open();
    const ed = await editor();
    await userEvent.click(within(within(ed).getByRole("group", { name: "지어낸 하나 고르기" })).getByRole("radio", { name: "지어낸 선택지 다" }));
    // 그 사이 같은 줄의 중간·완료를 바꿔 문서가 새 버전이 됐다(다른 칸도 서버에서 바뀌었다고 하자)
    const newer = { ...DOC, version: 4, content: { report_phase: "interim", values: { ...VALUES, line: "뒤에서 바뀐 줄" } } };
    f.qc.setQueryData(["runs", "report-doc", RID], { doc: newer });
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ base_version: 4, content: { report_phase: "interim", values: { ...VALUES, line: "뒤에서 바뀐 줄", pick_one: ["gamma"] } } });
  });
});

describe("내용 화면 — 표의 긴 칸·줄 지우기·묶음", () => {
  it("올린 파일의 5,000자 넘는 표 칸은 그 칸에 알리고, 그 표를 고쳐 거절되면 어느 표·몇 번째 줄인지 짚는다", async () => {
    const long = "가".repeat(MAX_CELL_CHARS + 1);
    const values = { ...VALUES, grid: [{ name: "지어낸 이름 하나" }, { memo: long }] };
    const doc = { ...DOC, content: { report_phase: "final", values } };
    const detail = "'지어낸 늘어나는 표' 표 2번째 줄의 칸 하나가 5,000자를 넘습니다. 줄여 주십시오.";
    const f = mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { doc };
        const body = JSON.parse(String(init.body)) as { content: { values: { grid: unknown } } };
        // 서버처럼 — 그 표를 바꿨을 때만 긴 칸을 본다
        return JSON.stringify(body.content.values.grid) === JSON.stringify(values.grid) ? { doc: { ...doc, version: 4, content: body.content }, saved: true } : problem(422, detail);
      },
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    const rows = within(grid).getAllByRole("group");
    const cell = within(rows[1]!).getByLabelText("지어낸 비고 열");
    expect(cell).toHaveAccessibleDescription("5,000자를 넘습니다 — 이 표를 고치려면 줄여야 저장됩니다");
    expect(cell).toHaveAttribute("aria-invalid", "true");
    expect(within(rows[0]!).getByLabelText("지어낸 이름 열")).not.toHaveAccessibleDescription();
    // 그 표의 다른 칸을 고쳐 저장 → 서버가 받지 않는다 → 어느 표·몇 번째 줄인지
    await userEvent.type(within(rows[0]!).getByLabelText("지어낸 비고 열"), "가");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    expect(await within(ed).findByText(detail)).toBeInTheDocument();
    expect(within(within(ed).getByTestId("report-edit-problems")).getByRole("listitem")).toHaveTextContent("'지어낸 늘어나는 표' — 2번째 줄의 칸이 5,000자를 넘습니다. 줄여 주십시오.");
    expect(puts(f.calls)).toHaveLength(1);
    // 긴 칸을 줄이면 표시가 사라진다
    await userEvent.clear(cell);
    expect(cell).not.toHaveAccessibleDescription();
    expect(within(ed).queryByTestId("report-edit-problems")).toBeNull();
  });

  it("줄을 지우면 포커스가 지운 자리에 올라온 줄의 첫 칸으로 간다 — 연달아 눌러도 다음 줄이 지워지지 않고 화면이 표 끝으로 튀지 않는다", async () => {
    const values = { ...VALUES, grid: [{ name: "지어낸 줄 하나" }, { name: "지어낸 줄 둘" }, { name: "지어낸 줄 셋" }, { name: "지어낸 줄 넷" }] };
    const f = open({ ...DOC, content: { report_phase: "final", values } });
    const ed = await editor();
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    const rows = () => within(grid).getAllByRole("group");
    const firstCell = (n: number) => within(rows()[n]!).getByLabelText("지어낸 이름 열");
    const add = within(grid).getByRole("button", { name: "지어낸 늘어나는 표 줄 더하기" });
    const user = userEvent.setup();
    // 가운데 줄을 지운다 → 그 자리에 올라온 줄(셋)의 첫 칸
    await user.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 2번째 줄 지우기" }));
    expect(rows()).toHaveLength(3);
    expect(firstCell(1)).toHaveValue("지어낸 줄 셋");
    expect(firstCell(1)).toHaveFocus();
    expect(add).not.toHaveFocus(); // 표 끝의 단추로 가지 않는다
    // 같은 자리에서 Enter·Space 를 다시 눌러도 줄은 지워지지 않는다(칸에 글자가 들어갈 뿐이다)
    await user.keyboard("{Enter}");
    await user.keyboard(" ");
    expect(rows()).toHaveLength(3);
    expect(String((firstCell(1) as HTMLTextAreaElement).value).trim()).toBe("지어낸 줄 셋");
    // 마지막 줄을 지우면 그 앞 줄의 첫 칸
    await user.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 3번째 줄 지우기" }));
    expect(rows()).toHaveLength(2);
    expect(firstCell(1)).toHaveFocus();
    // 모두 지우면 [줄 더하기]
    await user.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 1번째 줄 지우기" }));
    expect(firstCell(0)).toHaveFocus();
    await user.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 1번째 줄 지우기" }));
    expect(within(grid).queryAllByRole("group")).toHaveLength(0);
    expect(add).toHaveFocus();
    expect(f.calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);
  });

  it("빈 줄이 끼어 있어도 거절 뒤 화면이 짚는 줄과 서버가 알리는 줄이 같은 줄이다 — 보내기 전에 빈 줄을 접는다", async () => {
    const long = "가".repeat(MAX_CELL_CHARS + 1);
    const values = { ...VALUES, grid: [{ name: "지어낸 줄 하나" }, { name: "지어낸 줄 둘" }, { memo: long }] };
    const doc = { ...DOC, content: { report_phase: "final", values } };
    // 서버처럼 — 받은 값(빈 줄이 빠진 표)에서 긴 칸이 있는 줄 번호로 알린다
    mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { doc };
        const sentGrid = (JSON.parse(String(init.body)) as { content: { values: { grid: Record<string, string>[] } } }).content.values.grid;
        const n = sentGrid.findIndex((r) => Object.values(r).some((v) => v.length > MAX_CELL_CHARS)) + 1;
        return problem(422, `'지어낸 늘어나는 표' 표 ${n}번째 줄의 칸 하나가 5,000자를 넘습니다. 줄여 주십시오.`);
      },
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    // 2번째 줄을 비운다(빈 줄이 가운데 낀다) — 화면에서 긴 칸은 아직 3번째 줄이다
    await userEvent.clear(within(within(grid).getAllByRole("group")[1]!).getByLabelText("지어낸 이름 열"));
    expect(within(within(grid).getAllByRole("group")[2]!).getByLabelText("지어낸 비고 열")).toHaveAttribute("aria-invalid", "true");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    // 서버는 빈 줄을 뺀 2번째 줄로 알린다 — 화면도 빈 줄을 접어 같은 번호의 줄에 그 칸이 있다
    expect(await within(ed).findByText("'지어낸 늘어나는 표' 표 2번째 줄의 칸 하나가 5,000자를 넘습니다. 줄여 주십시오.")).toBeInTheDocument();
    expect(within(grid).getAllByRole("group").map((r) => r.getAttribute("aria-label"))).toEqual(["지어낸 늘어나는 표 1번째 줄", "지어낸 늘어나는 표 2번째 줄"]);
    expect(within(within(grid).getByRole("group", { name: "지어낸 늘어나는 표 2번째 줄" })).getByLabelText("지어낸 비고 열")).toHaveAttribute("aria-invalid", "true");
    expect(within(within(ed).getByTestId("report-edit-problems")).getByRole("listitem")).toHaveTextContent("'지어낸 늘어나는 표' — 2번째 줄의 칸이 5,000자를 넘습니다. 줄여 주십시오.");
  });

  it("같은 묶음 이름이 떨어져 두 번 나와도 서식 순서대로 머리글을 따로 보인다", async () => {
    const late = { ...byKey("line"), key: "late_line", title: "지어낸 뒤쪽 한 줄 칸", group: "지어낸 묶음 가" };
    mockFetch({ [`/v1/docs/${RID}`]: { doc: DOC }, "/v1/forms": { forms: [{ id: "bylaw_annex06", sections: [...SECTIONS, late] }] } });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    expect(within(ed).getAllByRole("heading").map((h) => h.textContent)).toEqual(["지어낸 묶음 가", "지어낸 묶음 나", "지어낸 묶음 가"]);
    // 뒤쪽 칸은 둘째 묶음의 표 뒤에 온다(앞 묶음으로 끌려가지 않는다)
    const fixed = within(ed).getByRole("group", { name: "지어낸 정해진 행 표" });
    const lateInput = within(ed).getByLabelText("지어낸 뒤쪽 한 줄 칸");
    expect(fixed.compareDocumentPosition(lateInput) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("내용 화면 — 올린 파일의 안내가 선택 칸·표에도 붙는다", () => {
  const UPLOAD: UploadView = {
    read: [],
    not_read: [
      { key: "pick_one", title: "지어낸 하나 고르기", reason: "표시를 찾지 못해 비웠습니다" },
      { key: "grid", title: "지어낸 늘어나는 표", reason: "칸을 찾지 못했습니다" },
    ],
    too_long: [],
    check: [
      { key: "pick_many", title: "지어낸 여럿 고르기", reason: "괄호 안에 글이 있어 표시 안 됨으로 읽었습니다" },
      { key: "fixed", title: "지어낸 정해진 행 표" },
    ],
    counts: { read: 0, not_read: 2, too_long: 0, check: 2 },
    phase_notice: null,
    truncated: false,
  };
  const UP_DOC = { ...DOC, content: { report_phase: "final", values: { ...VALUES, pick_one: [], grid: [] } }, meta: { report_upload: { read: [] } } };

  it("못 읽은 칸은 비어 있는 동안, 확인할 칸은 손대기 전까지 — 손대면 사라진다", async () => {
    open(UP_DOC, { [`/v1/reports/${RID}/upload`]: { upload: UPLOAD } });
    expect(await screen.findByTestId("report-upload-result")).toHaveTextContent("못 읽은 칸 2개");
    const ed = await editor();
    const one = within(ed).getByRole("group", { name: "지어낸 하나 고르기" });
    const many = within(ed).getByRole("group", { name: /지어낸 여럿 고르기/ });
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    const fixed = within(ed).getByRole("group", { name: "지어낸 정해진 행 표" });
    expect(one).toHaveAccessibleDescription("올린 파일: 표시를 찾지 못해 비웠습니다");
    expect(grid).toHaveAccessibleDescription("올린 파일: 칸을 찾지 못했습니다");
    expect(many).toHaveAccessibleDescription("올린 파일: 괄호 안에 글이 있어 표시 안 됨으로 읽었습니다");
    expect(fixed).toHaveAccessibleDescription("올린 파일: 읽은 표가 맞는지 확인해 주십시오"); // 까닭이 없으면 기본 문구
    // 글 칸에는 붙지 않았다
    expect(within(ed).getByLabelText("지어낸 한 줄 칸")).not.toHaveAccessibleDescription();

    await userEvent.click(within(one).getByRole("radio", { name: "지어낸 선택지 가" }));
    expect(one).not.toHaveAccessibleDescription();
    await userEvent.click(within(one).getByRole("radio", { name: "고르지 않음" })); // 다시 비우면 못 읽은 칸 안내가 돌아온다
    expect(one).toHaveAccessibleDescription("올린 파일: 표시를 찾지 못해 비웠습니다");

    await userEvent.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 줄 더하기" }));
    expect(grid).toHaveAccessibleDescription("올린 파일: 칸을 찾지 못했습니다"); // 빈 줄만으로는 아직 빈 표
    await userEvent.type(within(within(grid).getByRole("group")).getByLabelText("지어낸 이름 열"), "가");
    expect(grid).not.toHaveAccessibleDescription();

    await userEvent.click(within(many).getByRole("checkbox", { name: "지어낸 선택지 나" }));
    expect(many).not.toHaveAccessibleDescription();
    await userEvent.type(within(within(fixed).getAllByRole("group")[0]!).getByLabelText("지어낸 이름 열"), "가");
    expect(fixed).not.toHaveAccessibleDescription();
  });
});
