/** 보고서 패널의 "계획했던 성과"와 분야 칸 (ADR 0124) — 고른 것이 있을 때만 읽기 전용으로, 넣는 길 없음. 분야는 확인한 값만 빈칸에. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ProjectRef } from "@/app/feature";
import { clearSession, setSession } from "@/auth/session";
import { outcomeKeys } from "@/features/outcomes/api";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { ReportSection } from "./api";
import { confirmedField, fieldFilledInFile, fieldToShow, withField } from "./planned";
import ReportPanel from "./ReportPanel";

const PID = "p-aaaaaaaaaaaa";
const RID = "d-dddddddddddd";
const OID = "d-eeeeeeeeeeee";
const URL = `/v1/reports/projects/${PID}/planned`;
const OPTIONS = [
  { key: "management", title: "경영" },
  { key: "technology", title: "기술" },
];
const SECTIONS: ReportSection[] = [
  { key: "field", title: "분야", kind: "choice", group: "Ⅰ", options: OPTIONS },
  { key: "goal", title: "2. 연구목표", kind: "paragraphs", group: "Ⅱ" },
  { key: "intellectual_property", title: "1. 지식재산권", kind: "table", group: "Ⅲ", columns: [{ key: "title", title: "명칭" }] },
  { key: "other_outcomes", title: "6. 기타성과", kind: "paragraphs", group: "Ⅲ" },
];
const FORMS = { forms: [{ id: "bylaw_annex06", sections: SECTIONS }] };
const GROUPS = [
  {
    key: "intellectual_property",
    label: "지식재산권",
    items: [
      { title: "배수 감지 장치", kind_label: "특허" },
      { title: "배수 판독 프로그램", kind_label: "컴퓨터 프로그램" },
    ],
  },
  { key: "other_outcomes", label: "기타성과", items: [{ title: "<b>점검</b> 매뉴얼", kind_label: "매뉴얼·지침" }] },
];
const TECH = { field: "technology", field_label: "기술" };
const docOf = (values?: Record<string, unknown>, more = {}) => ({
  id: RID,
  version: 3,
  title: "완료 보고서",
  form_id: "bylaw_annex06",
  content: { report_phase: "final" as const, ...(values ? { values } : {}) },
  ...more,
});
const REPORT = { doc_id: RID, kind: "report" };
const OUTCOMES = { doc_id: OID, kind: "expected_outcomes" };

function open(routes: Record<string, unknown>, project: Partial<ProjectRef> = {}) {
  const f = mockFetch({ [`/v1/docs/${RID}`]: { doc: docOf({ goal: ["지어낸 목표"] }) }, "/v1/forms": FORMS, [URL]: { groups: GROUPS }, ...routes });
  const view = renderWithProviders(<ReportPanel project={{ id: PID, documents: [REPORT, OUTCOMES], ...project }} />);
  return { ...f, ...view, asked: () => f.calls.filter((c) => c.url === URL).length };
}
const puts = (calls: { url: string; init?: RequestInit }[]) => calls.filter((c) => c.init?.method === "PUT");
const sent = (calls: { url: string; init?: RequestInit }[], n = 0) =>
  (JSON.parse(String(puts(calls)[n]?.init?.body)) as { content: { values: Record<string, unknown> } }).content.values;
const editor = async () => {
  await userEvent.click(await screen.findByRole("button", { name: "완료 보고서 내용 넣기·고치기" }));
  return screen.findByRole("group", { name: "완료 보고서 내용" });
};
/** 저장을 받아 주는 서버 — 보낸 내용을 그대로 돌려준다 */
const saving = (doc: ReturnType<typeof docOf>) => ({
  [`/v1/docs/${RID}`]: (init?: RequestInit) =>
    init?.method === "PUT" ? { doc: { ...doc, version: 4, content: (JSON.parse(String(init.body)) as { content: unknown }).content }, saved: true } : { doc },
});

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("계획했던 성과", () => {
  it("묶음마다 이름과 종류를 글자로만 보이고, 넣는 단추가 없다 (axe 0)", async () => {
    const { container } = open({});
    const box = await screen.findByRole("region", { name: "계획했던 성과" });
    expect(box).toHaveTextContent("계획일 뿐 실적이 아닙니다 — 실제 실적은 직접 적어 주십시오.");
    expect(within(box).getAllByRole("term").map((t) => t.textContent)).toEqual(["지식재산권", "기타성과"]);
    expect(within(box).getAllByRole("listitem").map((t) => t.textContent)).toEqual([
      "배수 감지 장치 (특허)",
      "배수 판독 프로그램 (컴퓨터 프로그램)",
      "<b>점검</b> 매뉴얼 (매뉴얼·지침)",
    ]);
    expect(within(box).queryByRole("button")).toBeNull();
    expect(within(box).queryByRole("textbox")).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("고른 것이 없으면 구획이 없다 / 예상 성과(안) 문서가 없거나 모두 잠겼으면 묻지도 않는다", async () => {
    const none = open({ [URL]: { groups: [] } });
    await screen.findByRole("list", { name: "붙인 보고서" });
    await waitFor(() => expect(none.asked()).toBe(1));
    expect(screen.queryByText("계획했던 성과")).toBeNull();
    none.unmount();
    const without = open({}, { documents: [REPORT] });
    await screen.findByRole("button", { name: "완료 보고서 내용 넣기·고치기" });
    expect(without.asked()).toBe(0);
    without.unmount();
    const locked = open({}, { documents: [REPORT, { ...OUTCOMES, locked: true }] });
    await screen.findByRole("button", { name: "완료 보고서 내용 넣기·고치기" });
    expect(locked.asked()).toBe(0);
    expect(screen.queryByText("계획했던 성과")).toBeNull();
  });

  it("잠긴 문서가 섞여 있으면 몇 건이 빠졌는지 알린다", async () => {
    open({}, { documents: [REPORT, OUTCOMES, { doc_id: "d-ffffffffffff", kind: "expected_outcomes", locked: true }] });
    expect(await screen.findByTestId("planned-outcomes")).toHaveTextContent("잠긴 예상 성과(안) 문서 1건에서 고른 것은 빠져 있습니다.");
  });

  it("서버가 읽지 못한 문서도 몇 건이 빠졌는지 알린다 — 보일 것이 없어도", async () => {
    const some = open({ [URL]: { groups: GROUPS, unreadable: 2 } });
    expect(await screen.findByTestId("planned-outcomes")).toHaveTextContent("읽지 못한 예상 성과(안) 문서 2건에서 고른 것은 빠져 있습니다.");
    some.unmount();
    const none = open({ [URL]: { groups: [], unreadable: 1 } });
    expect(await screen.findByTestId("planned-unreadable")).toHaveTextContent("문서 1건에서");
    expect(screen.queryByTestId("planned-outcomes")).toBeNull();
    none.unmount();
    open({ [URL]: { groups: GROUPS, unreadable: 0 } });
    await screen.findByTestId("planned-outcomes");
    expect(screen.queryByTestId("planned-unreadable")).toBeNull();
  });

  it("불러오지 못해도 보고서 패널은 그대로 — 다시 불러올 수 있다", async () => {
    let n = 0;
    open({ [URL]: () => (n++ === 0 ? problem(500, "잠시 뒤 다시 시도해 주십시오.") : { groups: GROUPS }) });
    expect(await screen.findByTestId("planned-failed")).toHaveTextContent("계획했던 성과를 불러오지 못했습니다.");
    expect(await screen.findByRole("button", { name: "완료 보고서 내용 넣기·고치기" })).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "보고서 붙이기" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "다시 불러오기" }));
    expect(await screen.findByRole("region", { name: "계획했던 성과" })).toBeInTheDocument();
    expect(screen.queryByTestId("planned-failed")).toBeNull();
  });

  it("예상 성과에서 고른 것이 바뀌면 함께 새로 읽는다", async () => {
    const f = open({});
    await screen.findByTestId("planned-outcomes");
    await f.qc.invalidateQueries({ queryKey: ["outcomes", "list"] }); // 고른 것을 저장한 뒤 예상 성과 패널이 하는 일
    await waitFor(() => expect(f.asked()).toBe(2));
    expect(outcomeKeys.list(PID).slice(0, 2)).toEqual(["outcomes", "list"]);
  });

  it("고치는 화면의 그 칸에 참고 한 줄만 — 값은 비어 있고 저장해도 들어가지 않는다", async () => {
    const f = open(saving(docOf({ goal: ["지어낸 목표"] })));
    await screen.findByTestId("planned-outcomes");
    const ed = await editor();
    // 칸 제목 바로 아래 — 앞 칸의 것으로 읽히지 않는다
    expect(within(ed).getAllByTestId("planned-hint").map((p) => p.previousElementSibling?.textContent)).toEqual(["1. 지식재산권", "6. 기타성과"]);
    expect(within(ed).getByLabelText("6. 기타성과")).toHaveAccessibleDescription("계획했던 성과(실적 아님): <b>점검</b> 매뉴얼 (매뉴얼·지침)");
    expect(within(ed).getByTestId("report-table-intellectual_property")).toHaveAccessibleDescription(/^계획했던 성과\(실적 아님\): 배수 감지 장치/);
    expect(within(ed).getAllByTestId("planned-hint").map((p) => p.textContent)).toEqual([
      "계획했던 성과(실적 아님): 배수 감지 장치 (특허) · 배수 판독 프로그램 (컴퓨터 프로그램)",
      "계획했던 성과(실적 아님): <b>점검</b> 매뉴얼 (매뉴얼·지침)",
    ]);
    expect(within(ed).getByLabelText("6. 기타성과")).toHaveValue("");
    expect(within(ed).getByTestId("report-table-intellectual_property")).toHaveTextContent("적힌 줄이 없습니다.");
    await expectNoA11yViolations(ed);
    await userEvent.type(within(ed).getByLabelText("2. 연구목표"), " 고침");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ goal: ["지어낸 목표 고침"] });
  });
});

describe("분야 — 과제에서 확인한 값", () => {
  const field = (ed: HTMLElement) => within(ed).getByRole("group", { name: "분야" });

  it("비어 있으면 골라진 것으로 보이고 저장하면 들어간다", async () => {
    const f = open(saving(docOf({ goal: ["지어낸 목표"] })), { outcomes: TECH });
    expect(await screen.findByTestId("report-field-filled")).toHaveTextContent(
      "한글 파일의 분야 칸은 과제에서 확인한 분야(기술)로 채워 나갑니다. 빈칸으로 내려면 예상 성과(안)에서 분야 확인을 지우십시오. 공유받은 사람의 파일은 분야를 저장해야 채워집니다.",
    );
    const ed = await editor();
    expect(within(field(ed)).getByRole("radio", { name: "기술" })).toBeChecked();
    expect(field(ed)).toHaveAccessibleDescription(/과제에서 확인한 분야\(기술\)를 골라 두었습니다/);
    // 다른 칸만 고쳐도 함께 저장된다는 것을 단추 옆과 맨 위에서 알린다
    expect(within(ed).getByRole("button", { name: "저장" })).toHaveAccessibleDescription("분야(기술)도 함께 저장됩니다.");
    expect(ed).toHaveTextContent("고친 칸과 골라 둔 분야 칸만 바뀝니다.");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ goal: ["지어낸 목표"], field: ["technology"] });
    expect(f.calls.some((c) => c.url.includes("/field"))).toBe(false); // 과제의 분야는 건드리지 않는다
    await waitFor(() => expect(screen.queryByTestId("report-field-filled")).toBeNull()); // 이제 저장된 값이 있다
  });

  it("이미 고른 값은 덮지 않는다", async () => {
    const f = open(saving(docOf({ field: ["management"], goal: ["지어낸 목표"] })), { outcomes: TECH });
    const ed = await editor();
    expect(screen.queryByTestId("report-field-filled")).toBeNull();
    expect(within(field(ed)).getByRole("radio", { name: "경영" })).toBeChecked();
    expect(field(ed)).not.toHaveAccessibleDescription();
    expect(within(ed).queryByTestId("report-saves-field")).toBeNull();
    expect(ed).toHaveTextContent("고친 칸만 바뀝니다.");
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls).field).toEqual(["management"]);
  });

  it("직접 다른 값을 고르거나 비울 수 있다 — 비우면 저장하지 않고, 파일에는 확인값이 나간다고 알린다", async () => {
    const f = open(saving(docOf({ goal: ["지어낸 목표"] })), { outcomes: TECH });
    let ed = await editor();
    await userEvent.click(within(field(ed)).getByRole("radio", { name: "고르지 않음" }));
    expect(within(field(ed)).getByRole("radio", { name: "고르지 않음" })).toBeChecked();
    expect(field(ed)).toHaveAccessibleDescription("비워 두면 한글 파일의 분야 칸은 과제에서 확인한 분야(기술)로 채워 나갑니다. 빈칸으로 내려면 예상 성과(안)에서 분야 확인을 지우십시오.");
    expect(within(ed).queryByTestId("report-saves-field")).toBeNull();
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(1));
    expect(sent(f.calls)).toEqual({ goal: ["지어낸 목표"] });
    ed = await editor();
    await userEvent.click(within(field(ed)).getByRole("radio", { name: "경영" }));
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(2));
    expect(sent(f.calls, 1).field).toEqual(["management"]);
  });

  it("버전 충돌 뒤 — 다른 창에서 먼저 고른 분야를 확인값으로 덮지 않는다", async () => {
    const first = docOf({ goal: ["지어낸 목표"] });
    const latest = { ...first, version: 4, content: { report_phase: "final", values: { goal: ["지어낸 목표"], field: ["management"] } } };
    let gets = 0;
    const f = open(
      {
        [`/v1/docs/${RID}`]: (init?: RequestInit) => {
          if (init?.method !== "PUT") return { doc: gets++ === 0 ? first : latest };
          const body = JSON.parse(String(init.body)) as { base_version: number; content: unknown };
          return body.base_version === 4 ? { doc: { ...latest, version: 5, content: body.content }, saved: true } : problem(409, "다른 창에서 먼저 저장했습니다.");
        },
      },
      { outcomes: TECH },
    );
    const ed = await editor();
    await userEvent.click(within(ed).getByRole("button", { name: "저장" }));
    const conflict = await within(ed).findByRole("group", { name: "저장 충돌" });
    expect(conflict).toHaveTextContent("바뀌었습니다. 분야(기술)만 최신 내용 위에"); // 고친 칸은 없다
    expect(conflict).toHaveTextContent("최신 내용에 분야가 이미 골라져 있으면 그것을 그대로 둡니다.");
    await userEvent.type(within(ed).getByLabelText("2. 연구목표"), " 고침");
    expect(conflict).toHaveTextContent("내가 고친 칸 1개와 분야(기술)만 최신 내용 위에");
    await userEvent.click(within(conflict).getByRole("button", { name: "최신 내용에 내 고침을 얹어 다시 저장" }));
    await waitFor(() => expect(puts(f.calls)).toHaveLength(2));
    expect(sent(f.calls, 1).field).toEqual(["management"]);
  });

  it("올린 파일에서 못 읽은 까닭과 확인값 안내를 함께 보인다", async () => {
    const upload = {
      read: [],
      check: [],
      too_long: [],
      counts: { read: 0, not_read: 1, too_long: 0 },
      not_read: [{ key: "field", title: "분야", reason: "표시를 읽지 못했습니다" }],
    };
    const doc = docOf({ goal: ["지어낸 목표"] }, { meta: { report_upload: {} } });
    open({ [`/v1/docs/${RID}`]: { doc }, [`/v1/reports/${RID}/upload`]: { upload } }, { outcomes: TECH });
    await screen.findByTestId("report-upload-result");
    const ed = await editor();
    expect(field(ed)).toHaveAccessibleDescription(/골라 두었습니다.*올린 파일: 표시를 읽지 못했습니다/);
    await userEvent.click(within(field(ed)).getByRole("radio", { name: "고르지 않음" }));
    expect(field(ed)).toHaveAccessibleDescription(/비워 두면.*올린 파일: 표시를 읽지 못했습니다/);
  });

  it("서식 없는 보고서 — 한글 파일이 없으므로 파일을 채운다는 안내가 없다", async () => {
    open({ [`/v1/docs/${RID}`]: { doc: docOf({ goal: ["지어낸 목표"] }, { form_id: null }) } }, { outcomes: TECH });
    const ed = await editor();
    expect(within(field(ed)).getByRole("radio", { name: "기술" })).toBeChecked();
    await userEvent.click(within(field(ed)).getByRole("radio", { name: "고르지 않음" }));
    expect(field(ed)).not.toHaveAccessibleDescription();
    await userEvent.click(within(ed).getByRole("button", { name: "취소" }));
    expect(screen.queryByTestId("report-field-filled")).toBeNull();
  });

  it("확인 전에는 아무것도 고르지 않는다 / 갓 붙인 보고서는 분야 칸만 채운 양식이라고 알린다", async () => {
    const before = open({}, { outcomes: { field: null, field_label: null, guess: { field: "management", label: "경영" } } });
    const ed = await editor();
    expect(within(field(ed)).getByRole("radio", { name: "고르지 않음" })).toBeChecked();
    expect(screen.queryByTestId("report-field-filled")).toBeNull();
    before.unmount();
    open({ [`/v1/docs/${RID}`]: { doc: docOf() } }, { outcomes: TECH });
    expect(await screen.findByTestId("report-field-filled")).toHaveTextContent("적힌 내용이 없습니다. 한글 파일의 분야 칸은");
    expect(screen.queryByText("적힌 내용이 없어 빈 양식으로 내려받습니다.")).toBeNull();
  });

  it("규칙 — 서식과 맞지 않는 값·없는 선택지·서식 없는 보고서", () => {
    const tech = confirmedField({ id: PID, outcomes: TECH });
    expect(tech).toEqual({ key: "technology", label: "기술" });
    expect(confirmedField({ id: PID })).toBeNull();
    expect(confirmedField({ id: PID, outcomes: { field: null, field_label: null } })).toBeNull();
    for (const empty of [undefined, null, "", []]) expect(fieldToShow(SECTIONS, { field: empty }, tech)).toBe("technology");
    expect(fieldToShow(SECTIONS, { field: ["nope"] }, tech)).toBeNull(); // 못 읽는 값도 빈칸이 아니다
    expect(fieldToShow(SECTIONS, {}, { key: "elsewhere", label: "없는 분야" })).toBeNull();
    expect(fieldToShow(SECTIONS.slice(1), {}, tech)).toBeNull();
    expect(withField(SECTIONS, { field: ["management"] }, tech)).toEqual({ field: ["management"] });
    expect(withField(SECTIONS, { goal: ["가"] }, tech)).toEqual({ goal: ["가"], field: ["technology"] });
    expect(fieldFilledInFile(docOf(), tech)).toBe(true);
    expect(fieldFilledInFile(docOf({ field: ["management"] }), tech)).toBe(false);
    expect(fieldFilledInFile(docOf(undefined, { form_id: null }), tech)).toBe(false);
    expect(fieldFilledInFile(docOf(), null)).toBe(false);
  });
});
