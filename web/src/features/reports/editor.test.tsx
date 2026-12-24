/** 보고서 [내용 넣기·고치기] — 선택 칸·표 (ADR 0114). 자료는 모두 지어낸 것이다.
 *  시험 표 `tests/fixtures/reports/edit_cases.json` 은 파이썬 시험(`tests/domain/test_report_edit_rules.py`)이 함께 읽는다 —
 *  화면이 만드는 값(`want`)이 서버 서식 규칙을 지나도 그대로이고, 화면이 빈칸으로 보이는 값(`rejected`)은 서버도 받지 않는다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import table from "../../../../tests/fixtures/reports/edit_cases.json";
import { editable, type ReportSection, type UploadView } from "./api";
import { cellRows, grouped, isEmpty, load, MAX_CELL_CHARS, MAX_TABLE_ROWS, rowLimit, shownRows, touched, valueOf, valuesFrom, type EditorState } from "./model";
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
const DOC = { id: RID, version: 3, title: "지어낸 완료 보고서", content: { report_phase: "final", values: VALUES } };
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
    expect({ max_table_rows: MAX_TABLE_ROWS, max_cell_chars: MAX_CELL_CHARS }).toEqual(table.limits);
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

  it.each(table.rejected)("서버가 받지 않는 값은 빈칸 + 안내: $name", (c) => {
    const s = byKey(c.key);
    const got = load(SECTIONS, { [c.key]: c.stored });
    expect(got.misfit).toEqual({ [c.key]: true });
    expect(isEmpty(s, got.state)).toBe(true);
    // 저장하면 보이는 대로(빈칸) 보낸다 — 그대로 보내면 서버가 받지 않는다
    const sent = valuesFrom(SECTIONS, got.state, got, { [c.key]: c.stored });
    expect(sent[c.key]).toEqual(s.kind === "text" ? "" : []);
  });

  it("손대지 않으면 저장된 값 그대로 — 화면에 없는 칸과 서버가 받는 다른 꼴도 건드리지 않는다", () => {
    const old = {
      ...VALUES,
      pick_one: "beta", // 하나짜리 글 — 서버가 받는 꼴
      fixed: { second: { name: "지어낸 둘째" } }, // {행 key: 행} — 서버가 받는 꼴
      line: 12,
      elsewhere: { free: ["화면에 없는 칸"] },
    };
    const got = load(SECTIONS, old);
    expect(got.misfit).toEqual({});
    expect(got.state.choices.pick_one).toEqual(["beta"]);
    expect(got.state.tables.fixed).toEqual([{}, { name: "지어낸 둘째" }, {}]);
    expect(got.state.texts.line).toBe("12");
    expect(valuesFrom(SECTIONS, got.state, got, old)).toEqual(old);
    // 한 칸만 고치면 그 칸만 바뀐다
    const edited = { ...got.state, choices: { ...got.state.choices, pick_many: ["beta"] } };
    expect(valuesFrom(SECTIONS, edited, got, old)).toEqual({ ...old, pick_many: ["beta"] });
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
    const add = within(grid).getByRole("button", { name: "지어낸 늘어나는 표 줄 더하기" });
    expect(add).toBeEnabled();
    expect(within(grid).queryByText(/줄까지입니다/)).toBeNull();
    await userEvent.click(add);
    expect(within(grid).getAllByRole("group")).toHaveLength(MAX_TABLE_ROWS);
    expect(add).toBeDisabled();
    expect(within(grid).getByText(`표 하나는 ${MAX_TABLE_ROWS}줄까지입니다.`)).toBeInTheDocument();
    expect(within(within(grid).getAllByRole("group")[0]!).getByLabelText("지어낸 이름 열")).toHaveAttribute("maxlength", String(MAX_CELL_CHARS));
    await userEvent.click(within(grid).getByRole("button", { name: "지어낸 늘어나는 표 1번째 줄 지우기" }));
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

  it("서식과 맞지 않는 저장 값은 빈칸 + 안내로 보이고(화면이 깨지지 않는다) 저장하면 보이는 대로 보낸다", async () => {
    const stored = { ...VALUES, pick_one: ["nope"], grid: "지어낸 옛 글", fixed: [{ nope: "x" }] };
    const f = open({ ...DOC, content: { report_phase: "final", values: stored } });
    const ed = await editor();
    const one = within(ed).getByRole("group", { name: "지어낸 하나 고르기" });
    expect(within(one).getByRole("radio", { name: "고르지 않음" })).toBeChecked();
    expect(one).toHaveAccessibleDescription(/저장된 값이 서식과 맞지 않아 비워 보입니다/);
    const grid = within(ed).getByRole("group", { name: "지어낸 늘어나는 표" });
    expect(within(grid).getByText("적힌 줄이 없습니다.")).toBeInTheDocument();
    expect(grid).toHaveAccessibleDescription(/저장된 값이 서식과 맞지 않아 비워 보입니다/);
    // 맞는 칸에는 안내가 없다
    expect(within(ed).getByRole("group", { name: /지어낸 여럿 고르기/ })).not.toHaveAccessibleDescription();
    await userEvent.click(within(one).getByRole("radio", { name: "지어낸 선택지 가" }));
    expect(one).not.toHaveAccessibleDescription(); // 고치면 안내가 사라진다
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls).content.values).toEqual({ ...VALUES, pick_one: ["alpha"], grid: [], fixed: [] });
  });

  it("서버가 받지 않으면 그 문구를 보이고 화면은 그대로 남는다(버전 충돌 포함)", async () => {
    const f = mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => (init?.method === "PUT" ? problem(409, "다른 창에서 먼저 저장했습니다. 새로 불러온 뒤 다시 고쳐 주십시오.") : { doc: DOC }),
      "/v1/forms": FORMS,
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    const ed = await editor();
    await userEvent.click(within(within(ed).getByRole("group", { name: "지어낸 하나 고르기" })).getByRole("radio", { name: "지어낸 선택지 가" }));
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    expect(await within(ed).findByText(/다른 창에서 먼저 저장했습니다/)).toBeInTheDocument();
    expect(puts(f.calls)).toHaveLength(1);
    expect(within(within(ed).getByRole("group", { name: "지어낸 하나 고르기" })).getByRole("radio", { name: "지어낸 선택지 가" })).toBeChecked(); // 고친 것이 남아 있다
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
