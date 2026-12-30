/** 연구보고서 화면 둘째 묶음 (ADR 0140 덧붙임) — 떠날 때·뺄 때 묻기, 숫자 정하기, 알림의 건수, 초점, 그리고 #310 검토에서 시험이 놓친 자리. */
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link } from "react-router";
import { clearSession, setSession } from "@/auth/session";
import { dropRatings, takeRating } from "@/features/ratings/ask";
import { expectNoA11yViolations, mockFetch, type MockRoute, problem, renderWithProviders } from "@/test/utils";
import type { Missing, Outline, OwnView, Paragraph, ReportView } from "./api";
import { keptOutlines } from "./keptOutlines";
import { draftOf, follow, missingGroups, onlySourcesChanged, sourceNames } from "./model";
import ReportScreen from "./ReportScreen";
import { ABOUT, CHECK, FRESH, ID, job, OUTLINE, OWN, PIECE, SHARED } from "./testData";

const AT = `/v1/final-reports/${ID}`;
beforeEach(() => {
  keptOutlines.clear();
  dropRatings();
  history.replaceState(null, "", "/");
  setSession("c1", "staff", "직원");
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) {
    this.open = true;
  };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) {
    this.open = false;
  };
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
});
afterEach(async () => {
  // 떠나기를 묻느라 쌓아 둔 방문 기록 한 칸이 빠질 때까지 — 다음 시험의 뒤로 가기로 보이지 않게
  cleanup();
  await new Promise((r) => setTimeout(r, 20));
  vi.unstubAllGlobals();
  clearSession();
});

function open(view: ReportView, more: Record<string, MockRoute> = {}) {
  const mock = mockFetch({
    "/v1/final-reports/about": ABOUT,
    [`${AT}/outline`]: { outline: OUTLINE },
    [`${AT}/progress`]: { job: null, version: view.version },
    ...more,
    [AT]: more[AT] ?? { final_report: view },
  });
  const ui = (
    <>
      <Link to="/elsewhere">다른 메뉴</Link>
      <ReportScreen />
    </>
  );
  return { ...mock, ...renderWithProviders(ui, { route: `/final-reports/${ID}`, path: "/final-reports/:docId" }) };
}
const sent = (calls: { url: string; init?: RequestInit }[], method: string, path: string) => calls.filter((c) => c.init?.method === method && c.url.startsWith(path));
const reads = (calls: { url: string; init?: RequestInit }[], url: string) => calls.filter((c) => c.url === url && (c.init?.method ?? "GET") === "GET").length;
const bodyOf = (c: { init?: RequestInit } | undefined) => JSON.parse(String(c?.init?.body)) as Record<string, unknown>;
const step = (id: string) => screen.findByTestId(`step-${id}`);
const READY: OwnView = { ...FRESH, version: 2, sources: OWN.sources };
const CONFIRMED: Outline = { ...OUTLINE, plan: { ...OUTLINE.plan!, by: "user" } };
const WRITING = { [`${AT}/progress`]: { job: job(), version: 5 } };
const never = () => new Promise(() => undefined);
const para = (id: string, text: string, needs: string[]): Paragraph => ({ kind: "paragraph", id, text, bold: [], refs: [], quote: false, origin: "ai", needs, checks: [] });
const withBlocks = (blocks: Paragraph[], more: Partial<OwnView> = {}): OwnView => {
  const [c1, c2] = OWN.report.chapters;
  return { ...OWN, ...more, report: { ...OWN.report, chapters: [{ ...c1!, sections: [{ ...c1!.sections[0]!, blocks }] }, c2!] } };
};
const showPart = async (name: string) => {
  await userEvent.selectOptions(within(await step("body")).getByLabelText("볼 곳"), name);
  return screen.getByTestId("report-part");
};
const file = (name: string) => new File(["1"], name);

describe("순수 함수", () => {
  it("고치던 목차를 새 자료에 맞춘다 — 없어진 자료는 빠지고 새 자료는 말없이 사라지지 않는다", () => {
    const latest: Outline = { ...OUTLINE, plan: null, units: [...OUTLINE.units.filter((u) => u.id !== "u2"), { ...OUTLINE.units[0]!, id: "u9" }], objects: [OUTLINE.objects[1]!] };
    const draft = draftOf(OUTLINE)!;
    draft.chapters[1]!.sections[1]!.objects = ["o1", "o2"];
    const next = follow(draft, latest);
    expect(next.chapters.map((c) => c.sections.map((s) => s.units))).toEqual([[["u1"]], [[], []], [[]]]);
    expect(next.chapters[1]!.sections[1]!.objects).toEqual(["o2"]);
    expect(next.unused).toEqual(["u3", "u9"]);
    expect(onlySourcesChanged(OUTLINE, latest)).toBe(true);
  });
  it("장 이름이 달라졌거나 자료가 그대로면 사람에게 묻는다", () => {
    const plan = { ...OUTLINE.plan!, chapters: OUTLINE.plan!.chapters.map((c) => ({ ...c, title: `${c.title}!` })) };
    expect(onlySourcesChanged(OUTLINE, { ...OUTLINE, plan, units: [] })).toBe(false);
    expect(onlySourcesChanged(OUTLINE, { ...OUTLINE, unused_units: [] })).toBe(false);
  });
  it("같은 이름의 파일에는 몇 번째인지 붙는다", () => {
    expect([...sourceNames([{ id: "a", name: "가" }, { id: "b", name: "나" }, { id: "c", name: "가" }]).values()]).toEqual(["가 (1번째)", "나", "가 (2번째)"]);
  });
  it("종류마다 나누고 하나도 빠뜨리지 않는다", () => {
    const kinds: Missing["kind"][] = ["figure", "text", "table", "chapter", "sentence", "text"];
    const items = kinds.map((kind) => ({ ...OWN.missing[0]!, kind }));
    expect(missingGroups(items).map(([k, l]) => [k, l.length])).toEqual([["chapter", 1], ["text", 2], ["sentence", 1], ["table", 1], ["figure", 1]]);
  });
});

describe("비워 둔 자리의 까닭", () => {
  it("숫자를 기다릴 때만 숫자 고르기, 손으로 고칠 곳과 모르는 값은 다른 말을 한다 (axe 0)", async () => {
    const { container } = open(withBlocks([para("p1", "", ["hand", "number:n1"]), para("p2", "", ["later"]), para("p3", "", ["later", "number:n1"]), para("p4", "글이 있는 문단", ["number:n1", "hand"])]));
    await showPart("제1장 서론");
    const [hand, other, number, filled] = ["p1", "p2", "p3", "p4"].map((id) => screen.getByTestId(`needs-${id}`));
    expect(hand).toHaveTextContent("다시 쓰지 못해 비워 둔 자리입니다. 직접 고쳐 주십시오.");
    expect(within(hand!).queryByRole("button")).toBeNull();
    expect(other).toHaveTextContent("확인이 필요합니다.");
    expect(within(other!).queryByRole("button")).toBeNull();
    expect(number).toHaveTextContent("자료마다 숫자가 달라 비워 둔 자리입니다.");
    expect(screen.getByText("글이 있는 문단")).toBeInTheDocument();
    expect(filled).toHaveTextContent("고른 숫자로 다시 쓰지 못했습니다. 직접 고쳐 주십시오.");
    await expectNoA11yViolations(container);
  });
  it("[숫자 고르기]는 접어 둔 묶음을 펴고 그 숫자로, 목록에 없는 숫자면 묶음의 제목으로 간다", async () => {
    open(withBlocks([para("p1", "", ["later", "number:n1"]), para("p2", "", ["number:n7"])]));
    await showPart("제1장 서론");
    const checks = await step("checks");
    const fold = within(checks).getByRole("button", { name: "4. 확인할 것" });
    await userEvent.click(fold);
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(within(screen.getByTestId("needs-p1")).getByRole("button", { name: "숫자 고르기 — 막힘 건수" }));
    expect(fold).toHaveAttribute("aria-expanded", "true");
    await waitFor(() => expect(document.getElementById("number-n1")).toHaveFocus());
    await userEvent.click(within(screen.getByTestId("needs-p2")).getByRole("button", { name: "숫자 고르기" }));
    await waitFor(() => expect(document.getElementById("check-numbers")).toHaveFocus());
  });
  it("공유받은 사람에게는 번호 없이 오고 단추가 없다", async () => {
    open({ ...SHARED, report: withBlocks([para("p1", "", ["number"])]).report });
    await userEvent.selectOptions(await screen.findByLabelText("볼 곳"), "제1장 서론");
    expect(screen.getByTestId("needs-p1")).toHaveTextContent("자료마다 숫자가 달라");
    expect(within(screen.getByTestId("needs-p1")).queryByRole("button")).toBeNull();
  });
});

describe("목차의 상태", () => {
  it("확정 전 제안이면 그렇다고 적고, 고치지 않아도 [목차만 저장]이 된다. 장만 쓰기는 어느 목차인지 말한다", async () => {
    const { calls } = open(OWN, { [`${AT}/outline`]: (init?: RequestInit) => (init?.method === "PUT" ? { final_report: { ...OWN, version: 6 } } : { outline: { ...OUTLINE, plan: { ...OUTLINE.plan!, note: "규칙으로 나눴다는 서버의 글" } } }) });
    const outline = await step("outline");
    expect(await within(outline).findByTestId("outline-state")).toHaveTextContent("확정 전 제안입니다. 저장하기 전까지 쓰기는 앞서 확정한 목차로 합니다.");
    expect(outline).toHaveTextContent("규칙으로 나눴다는 서버의 글");
    const write = await step("write");
    await userEvent.click(within(write).getByRole("button", { name: "이 장만 쓰기 — 제1장 서론" }));
    expect(within(write).getByRole("alertdialog")).toHaveTextContent("새로 제안받은 목차는 아직 확정하지 않아, 앞서 확정한 목차로 씁니다.");
    await userEvent.click(within(outline).getByText("목차만 저장"));
    await waitFor(() => expect(sent(calls, "PUT", `${AT}/outline`)).toHaveLength(1));
    expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(0);
  });
  it("확정한 목차에는 그 표시가 없고, 고치기 전에는 저장할 것도 없다", async () => {
    open(OWN, { [`${AT}/outline`]: { outline: CONFIRMED } });
    const outline = await step("outline");
    const save = await within(outline).findByText("목차만 저장");
    expect(save).toBeDisabled();
    expect(within(outline).queryByTestId("outline-state")).toBeNull();
    const write = await step("write");
    await userEvent.click(within(write).getByRole("button", { name: "이 장만 쓰기 — 제1장 서론" }));
    expect(within(write).getByRole("alertdialog")).toHaveTextContent("확정한 목차로 씁니다.");
    expect(within(write).getByRole("button", { name: "그대로 두기" })).toHaveFocus();
    await userEvent.click(within(write).getByRole("button", { name: "그대로 두기" }));
    await waitFor(() => expect(within(write).getByRole("button", { name: "이 장만 쓰기 — 제1장 서론" })).toHaveFocus());
  });
  it("확정한 목차는 고치지 않았어도 다시 제안받기 전에 묻고, 받은 뒤 초점은 목차로 간다", async () => {
    const { calls } = open(OWN, { [`${AT}/outline`]: { outline: CONFIRMED }, [`${AT}/ai/outline`]: { outline: OUTLINE } });
    const outline = await step("outline");
    await userEvent.click(within(outline).getByRole("button", { name: "2. 목차 정하기" }));
    await userEvent.click(await within(outline).findByRole("button", { name: "목차 다시 제안받기" }));
    expect(sent(calls, "POST", `${AT}/ai/outline`)).toHaveLength(0);
    await userEvent.click(within(outline).getByRole("button", { name: "바꾸기" }));
    await waitFor(() => expect(within(outline).getByRole("list", { name: "목차" })).toHaveFocus());
  });
  it("고치는 사이 다른 칸이 저장돼 버전이 올랐으면 그 버전으로 저장한다", async () => {
    let version = 2;
    const { calls, qc } = open(READY, { [`${AT}/outline`]: (init?: RequestInit) => (init?.method === "PUT" ? { final_report: { ...READY, version: 8 } } : { outline: { ...OUTLINE, version } }) });
    const outline = await step("outline");
    await userEvent.type(await within(outline).findByLabelText("장 이름 2"), "x");
    version = 7;
    await act(() => qc.invalidateQueries());
    expect(within(outline).queryByRole("alert")).toBeNull();
    await userEvent.click(within(outline).getByRole("button", { name: "목차만 저장" }));
    await waitFor(() => expect(bodyOf(sent(calls, "PUT", `${AT}/outline`)[0]).base_version).toBe(7));
  });
  it.each(["새 목차 불러오기", "고치던 목차 이어 쓰기"])("다른 창에서 목차가 바뀌면 고치던 것을 그대로 보이며 묻는다 — %s", async (choice) => {
    let plan = OUTLINE.plan!;
    const { qc } = open(READY, { [`${AT}/outline`]: () => ({ outline: { ...OUTLINE, plan } }) });
    const outline = await step("outline");
    await userEvent.type(await within(outline).findByLabelText("장 이름 2"), " 내 것");
    plan = { ...plan, by: "user", chapters: plan.chapters.map((c) => (c.id === "c2" ? { ...c, title: "남이 바꾼 장" } : c)) };
    await act(() => qc.invalidateQueries());
    await within(outline).findByRole("alert");
    expect(within(outline).getByLabelText("장 이름 2")).toHaveValue("원인 내 것");
    expect(within(outline).getByRole("button", { name: "이 목차로 쓰기" })).toBeDisabled();
    await userEvent.click(within(outline).getByRole("button", { name: choice }));
    expect(within(outline).getByLabelText("장 이름 2")).toHaveValue(choice.startsWith("새") ? "남이 바꾼 장" : "원인 내 것");
    expect(within(outline).queryByRole("alert")).toBeNull();
    expect(within(outline).getByRole("button", { name: "이 목차로 쓰기" })).toBeEnabled();
  });
});

describe("떠날 때", () => {
  const edit = async () => userEvent.type(await within(await step("outline")).findByLabelText("장 이름 2"), "x");
  const reload = () => {
    const e = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(e);
    return e.defaultPrevented;
  };
  it("고친 목차가 있으면 다른 메뉴·새로 고침·뒤로 가기에서 묻고, 머물면 그대로다 (axe 0)", async () => {
    const { container } = open(READY);
    await within(await step("outline")).findByLabelText("장 이름 2");
    expect(reload()).toBe(false);
    await edit();
    expect(reload()).toBe(true);
    await userEvent.click(screen.getByRole("link", { name: "다른 메뉴" }));
    const dialog = screen.getByRole("dialog", { name: "이 화면을 떠나시겠습니까?" });
    expect(dialog).toHaveTextContent("고친 목차를 저장하지 않았습니다.");
    expect(dialog).not.toHaveTextContent("파일");
    await expectNoA11yViolations(container);
    await userEvent.click(within(dialog).getByRole("button", { name: "머물기" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByLabelText("장 이름 2")).toHaveValue("원인x");
    act(() => history.back());
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });
  it("그래도 나가면 나가고, 이 창에서 다시 열면 고치던 목차가 있다. 저장하면 더 묻지 않는다", async () => {
    const put = { [`${AT}/outline`]: (init?: RequestInit) => (init?.method === "PUT" ? { final_report: { ...READY, version: 3 } } : { outline: OUTLINE }) };
    const first = open(READY, put);
    await edit();
    await userEvent.click(screen.getByRole("link", { name: "다른 메뉴" }));
    await userEvent.click(screen.getByRole("button", { name: "그래도 나가기" }));
    await waitFor(() => expect(screen.queryByTestId("step-outline")).toBeNull());
    first.unmount();
    open(READY, put);
    expect(await screen.findByText(/저장하지 않고 떠났던 목차입니다/)).toBeInTheDocument();
    expect(screen.getByLabelText("장 이름 2")).toHaveValue("원인x");
    await userEvent.click(screen.getByRole("button", { name: "목차만 저장" }));
    await waitFor(() => expect(reload()).toBe(false));
    expect(keptOutlines.size).toBe(0);
  });
  it("떠난 뒤에도 저장하지 않은 목차가 남아 있으면 새로 고침·로그아웃을 붙잡고, 지우면 놓아준다", async () => {
    const first = open(READY);
    await edit();
    await userEvent.click(screen.getByRole("link", { name: "다른 메뉴" }));
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator) as Navigator, { clipboard: { writeText } }));
    fireEvent.click(screen.getByRole("button", { name: "목차 복사" }));
    expect(writeText).toHaveBeenCalledWith("서론\n  목적\n원인x\n  분석\n  대책\n결론\n  요약\n부록: 점검표");
    fireEvent.click(screen.getByRole("button", { name: "그래도 나가기" }));
    await waitFor(() => expect(screen.queryByTestId("step-outline")).toBeNull());
    first.unmount();
    expect(keptOutlines.size).toBe(1);
    expect(reload()).toBe(true);
    keptOutlines.delete(ID);
    expect(reload()).toBe(false);
  });
  it("올리는 중이면 남은 파일 수를 말하고, 나가면 올리기를 끊는다", async () => {
    let stop: AbortSignal | null | undefined;
    const { unmount } = open(FRESH, {
      [`${AT}/files`]: (init?: RequestInit) => {
        stop = init?.signal;
        return never();
      },
    });
    fireEvent.drop(await screen.findByTestId("drop-zone"), { dataTransfer: { files: [file("가.docx"), file("나.docx")] } });
    await waitFor(() => expect(reload()).toBe(true));
    await userEvent.click(screen.getByRole("link", { name: "다른 메뉴" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("아직 올리지 못한 파일이 2개 있습니다.");
    unmount();
    expect(stop?.aborted).toBe(true);
  });
  it("끌어 놓기 칸 밖에 떨어뜨린 파일은 막고, 글을 끄는 것은 막지 않는다", async () => {
    open(FRESH);
    await screen.findByTestId("drop-zone");
    const fire = (type: string, types: string[]) => {
      const e = Object.assign(new Event(type, { bubbles: true, cancelable: true }), { dataTransfer: { types, dropEffect: "copy", files: [] } });
      document.body.dispatchEvent(e);
      return e.defaultPrevented;
    };
    expect([fire("dragover", ["Files"]), fire("drop", ["Files"]), fire("drop", ["text/plain"])]).toEqual([true, true, false]);
  });
});

describe("자료 빼기와 다시 올리기", () => {
  const counted: OwnView = { ...READY, sources: OWN.sources.map((s, i) => ({ ...s, name: "같은.hwpx", used: { paragraphs: i ? 0 : 4, objects: i ? 0 : 2 } })) };
  it("한 번 더 묻고 서버가 센 수를 말하며, 고치던 목차를 잃지 않고 초점은 다음 자료로 간다 (axe 0)", async () => {
    let dropped = false;
    const after: Outline = { ...OUTLINE, version: 3, plan: null, units: OUTLINE.units.filter((u) => u.id !== "u2"), unused_units: [], unused_objects: [] };
    const { calls, container } = open(counted, {
      [`${AT}/outline`]: () => ({ outline: dropped ? after : OUTLINE }),
      [`${AT}/sources/src1`]: () => {
        dropped = true;
        return { final_report: { ...counted, version: 3, sources: [counted.sources[1]!] } };
      },
    });
    await userEvent.type(await within(await step("outline")).findByLabelText("장 이름 2"), "x");
    const open1 = () => userEvent.click(screen.getByRole("button", { name: "빼기 — 같은.hwpx (1번째)" }));
    await open1();
    const ask = screen.getByRole("alertdialog", { name: "자료 빼기 확인 — 같은.hwpx (1번째)" });
    expect(ask).toHaveTextContent("원본이 지워지고 목차에서도 이 자료가 빠집니다. 이 자료로 쓴 문단 4곳과 표·그림 2개는 본문에 그대로 남지만");
    expect(sent(calls, "DELETE", AT)).toHaveLength(0);
    await expectNoA11yViolations(container);
    await userEvent.click(within(ask).getByRole("button", { name: "그대로 두기" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "빼기 — 같은.hwpx (1번째)" })).toHaveFocus());
    await open1();
    await userEvent.click(screen.getByRole("button", { name: "빼기" }));
    await waitFor(() => expect(screen.getByTestId("source-src2")).toHaveFocus());
    expect(sent(calls, "DELETE", `${AT}/sources/src1`)).toHaveLength(1);
    expect(await screen.findByText(/자료가 바뀌어 고치던 목차를 맞췄습니다/)).toBeInTheDocument();
    expect(screen.getByLabelText("장 이름 2")).toHaveValue("원인x");
    expect(screen.queryByText("막힘 원인")).toBeNull();
    expect(screen.getByRole("button", { name: "이 목차로 쓰기" })).toBeEnabled();
  });
  it("옛 서버라 수가 없으면 수를 지어내지 않고, 쓴 글이 없으면 없다고 한다", async () => {
    const { unmount } = open(READY);
    await userEvent.click(await screen.findByRole("button", { name: "빼기 — 가.hwpx" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("이미 쓴 글은 본문에 그대로 남지만");
    unmount();
    open(counted);
    await userEvent.click(await screen.findByRole("button", { name: "빼기 — 같은.hwpx (2번째)" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent("이 자료로 쓴 글은 아직 없습니다.");
  });
  it("올리지 못한 파일은 [다시 올리기], 너무 큰 파일에는 그 단추가 없다. 받는 형식은 서버의 것", async () => {
    let n = 0;
    const { calls } = open({ ...FRESH, limits: { ...FRESH.limits, max_file_bytes: 5 } }, { [`${AT}/files`]: () => ((n += 1) === 1 ? problem(503, "지금 올리는 파일이 많습니다.") : { final_report: { ...FRESH, version: 2, sources: OWN.sources } }) });
    const zone = await screen.findByTestId("drop-zone");
    await waitFor(() => expect(zone.querySelector("input")).toHaveAttribute("accept", ".hwpx,.docx"));
    fireEvent.drop(zone, { dataTransfer: { files: [file("가.docx"), new File(["123456"], "큰.docx")] } });
    await userEvent.click(await screen.findByRole("button", { name: "다시 올리기 — 가.docx" }));
    await screen.findByRole("list", { name: "올린 자료" });
    expect(sent(calls, "POST", `${AT}/files`)).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "다시 올리기 — 큰.docx" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "목록에서 지우기 — 큰.docx" }));
    expect(screen.queryByRole("list", { name: "올리는 파일" })).toBeNull();
  });
  it("올리는 중에 취소하면 그 요청을 끊고 다음 파일로 간다", async () => {
    const { calls } = open(FRESH, {
      [`${AT}/files`]: (init?: RequestInit) => new Promise((_, no) => init?.signal?.addEventListener("abort", () => no(new DOMException("끊음", "AbortError")))),
    });
    fireEvent.drop(await screen.findByTestId("drop-zone"), { dataTransfer: { files: [file("가.docx"), file("나.docx")] } });
    await userEvent.click(await screen.findByRole("button", { name: "취소 — 가.docx" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/files`)).toHaveLength(2));
    expect(sent(calls, "POST", `${AT}/files`)[0]!.init?.signal?.aborted).toBe(true);
    expect(screen.queryByText("가.docx")).toBeNull();
  });
  it("쓰는 동안에는 뺄 수도, 끌어 놓을 수도 없고 까닭을 말한다", async () => {
    const { calls } = open(OWN, WRITING);
    expect(await screen.findByText("쓰는 동안에는 자료를 바꿀 수 없습니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("빼기 — 가.hwpx")).toBeDisabled();
    fireEvent.drop(screen.getByTestId("drop-zone"), { dataTransfer: { files: [file("가.docx")] } });
    expect(screen.queryByRole("list", { name: "올리는 파일" })).toBeNull();
    expect(sent(calls, "POST", AT)).toHaveLength(0);
  });
});

describe("숫자 정하기", () => {
  const PUT = `${AT}/numbers/n1`;
  const chosen = (value: string | null, more: Partial<OwnView["number_conflicts"][number]> = {}): OwnView => ({ ...OWN, number_conflicts: [{ ...OWN.number_conflicts[0]!, chosen: value, ...more }] });
  const box = () => screen.findByTestId("check-numbers");
  it("화살표로 옮기는 동안 저장하지 않고 Enter 로 정하며, 초점은 그 자리에 남는다", async () => {
    const { calls } = open(OWN, { [PUT]: { final_report: { ...chosen("12건"), version: 6 } } });
    const at = await box();
    expect(at).toHaveTextContent("같은 항목인지 확인해 주십시오");
    const [first] = within(at).getAllByRole("radio");
    act(() => first!.focus());
    await userEvent.keyboard("{Enter}");
    expect(sent(calls, "PUT", AT)).toHaveLength(0);
    await userEvent.keyboard(" ");
    expect(first).toBeChecked();
    expect(at).toHaveTextContent("아직 정하지 않았습니다.");
    expect(sent(calls, "PUT", AT)).toHaveLength(0);
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(sent(calls, "PUT", PUT)).toHaveLength(1));
    expect(bodyOf(sent(calls, "PUT", PUT)[0]).value).toBe("12건");
    await waitFor(() => expect(document.getElementById("number-n1")).toHaveFocus());
    expect(at).toHaveTextContent("아직 본문에 들어가지 않았습니다.");
  });
  it("[고르지 않음으로]는 빈 값을 보내고, 남은 숫자는 서버의 안내와 다시 쓸 문단 수로 보인다. 확실한 항목에는 되묻는 글이 없다", async () => {
    const left = "고르지 않음으로 바꾼 숫자가 본문 2곳에 아직 남아 있습니다.";
    const { calls } = open(chosen("12건", { applied: true, sure: true }), {
      [PUT]: { final_report: { ...chosen(null, { sure: true }), version: 6, numbers_pending: 2, missing: [{ kind: "text", name: "막힘 건수", reason: left, where: "", source: null, block: null }] } },
    });
    const at = await box();
    expect(at).not.toHaveTextContent("같은 항목인지");
    expect(at).not.toHaveTextContent("맞는 것을 고르기 전에는 본문에 쓰지 않습니다");
    await userEvent.click(within(at).getByRole("button", { name: "고르지 않음으로 — 막힘 건수" }));
    await waitFor(() => expect(bodyOf(sent(calls, "PUT", PUT)[0])).toEqual({ base_version: 5, value: null }));
    expect(await screen.findByText(left)).toBeVisible();
    expect(within(at).getByText("다시 쓰거나 살펴볼 문단 2곳")).toBeInTheDocument();
    expect(within(at).getByRole("button", { name: "고른 숫자로 다시 쓰기" })).toBeEnabled();
  });
  it("바뀌지 않고 남은 자리를 장·절과 문장, 고른 값과 남은 값으로 보이고, 누르면 그 문단으로 간다 — 요약문도, 빈 자리도", async () => {
    const place = (more: object) => ({ chapter: "제 1 장 서론", section: "1.1 배경", paragraph: "p1", sentence: "막힘은 15건이다.", chosen: "12건", value: "15건", ...more });
    const summary = "sm1";
    const left = [place({ chapter: "요약문", section: "연구결과", paragraph: summary, sentence: "요약에서도 15건이다." }), place({}), place({ sentence: "", value: "" })];
    open(chosen("12건", { left }));
    const list = within(await box()).getByTestId("left-n1");
    expect(list).toHaveTextContent("고른 숫자로 바뀌지 않은 곳 3곳");
    expect(list).toHaveTextContent("다시 쓰기로는 바꿀 수 없는 곳입니다.");
    const rows = within(list).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("요약문 — 연구결과요약에서도 15건이다.고른 값 12건 · 남은 값 15건");
    expect(rows[2]).toHaveTextContent("이 자리가 비어 있습니다.고른 값 12건");
    expect(rows[2]).not.toHaveTextContent("남은 값");
    await userEvent.click(within(rows[1]!).getByRole("button", { name: "제 1 장 서론 — 1.1 배경" }));
    await waitFor(() => expect(document.getElementById("b-p1")).toHaveFocus());
    await userEvent.click(within(rows[0]!).getByRole("button", { name: "요약문 — 연구결과" }));
    await waitFor(() => expect(document.getElementById(`b-${summary}`)).toHaveFocus());
  });
  it("고칠 자리마다 편집 화면의 그 자리로 이어 준다 — 표지·장·절 제목, 표, 그림 이름, 직접 고칠 문단, 남은 자리", async () => {
    const on = { "/healthz": { status: "ok", features: { editor: true } } };
    const left = [{ chapter: "제 1 장 서론", section: "", paragraph: "p1", sentence: "문장", chosen: "12건", value: "15건" }];
    const view: OwnView = structuredClone({ ...chosen("12건", { left }), ...notices });
    const s1 = view.report.chapters[0]!.sections[0]!;
    s1.blocks = [...s1.blocks, { ...para("p9", "", ["hand"]) }];
    const first = open(view, on);
    const at = (x: HTMLElement) => within(x).getAllByTestId("editor-link").map((a) => new URL((a as HTMLAnchorElement).href).searchParams.get("at"));
    expect(within(await box()).queryByRole("button", { name: /편집 화면/ })).toBeNull();
    await within(await box()).findAllByTestId("editor-link");
    expect(at(within(await box()).getByTestId("left-n1"))).toEqual(["p1"]);
    expect(at(within(await box()).getByTestId("outside-text"))).toEqual(["front.title", "c2", "s1"]);
    const part = await showPart("제1장 서론");
    expect(at(part)).toEqual(["s1", "t1", "f1.title", "p9"]);
    expect(at(await step("body"))[0]).toBe("s1"); // 이 부분을 — 첫 절부터
    await expectNoA11yViolations(first.container);
    first.unmount();
    const writing = open(view, { ...on, ...WRITING });
    await showPart("제1장 서론");
    await within(await box()).findByText("쓰는 동안에는 고를 수 없습니다.");
    expect(screen.queryAllByTestId("editor-link")).toHaveLength(0);
    writing.unmount();
    open({ ...view, editable: false, shared: true } as unknown as ReportView, on);
    await screen.findByTestId("report-part");
    await userEvent.selectOptions(screen.getByLabelText("볼 곳"), "제1장 서론");
    expect(document.getElementById("b-t1")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryAllByTestId("editor-link")).toHaveLength(0);
    // 서버가 잘못 실어 보내도 공유받은 사람에게는 남은 숫자의 안내를 그리지 않는다
    expect(screen.queryAllByTestId("number-left")).toHaveLength(0);
  });
  it("다시 쓰기 전이면 다시 쓰기부터 권하고, 많으면 접으며, 남은 것이 없거나 칸이 없으면 목록도 없다", async () => {
    const left = Array.from({ length: 7 }, (_, i) => ({ chapter: "제 1 장 서론", section: "", paragraph: "p1", sentence: `문장 ${i}`, chosen: "12건", value: "15건" }));
    const { unmount } = open({ ...chosen("12건", { left }), numbers_pending: 7 });
    const list = within(await box()).getByTestId("left-n1");
    expect(list).toHaveTextContent("먼저 아래 [고른 숫자로 다시 쓰기]를 눌러 주십시오.");
    expect(within(list).getAllByRole("listitem")).toHaveLength(5);
    await userEvent.click(within(list).getByRole("button", { name: "나머지 2곳 보기" }));
    expect(within(list).getAllByRole("listitem")).toHaveLength(7);
    unmount();
    open(chosen("12건", { applied: true, left: [] }));
    expect(await box()).toHaveTextContent("본문에 들어갔습니다.");
    expect(screen.queryByTestId("left-n1")).toBeNull();
  });
  const notices = {
    object_notices: [{ id: "t1", text: "주: 서버의 안내 하나" }, { id: "t1", text: "주: 서버의 안내 둘" }, { id: "f1", text: "주: 그림의 안내" }],
    title_notices: [{ id: "front", value: "52건", chosen: "49건" }, { id: "c2", value: "15건", chosen: "12건" }, { id: "s1", value: "9건", chosen: null }],
  };
  it("표·그림과 제목에 남은 숫자 — 목록에 서버의 글로 보이고, 누르면 그 자리로 간다. 표 밑과 제목 밑에도 보인다", async () => {
    open({ ...chosen("12건", { left: [] }), ...notices });
    const list = within(await box()).getByTestId("outside-text");
    expect(list).toHaveTextContent("고르지 않은 숫자가 든 제목 3곳");
    expect(list).toHaveTextContent("고르지 않은 숫자가 든 표·그림 2개");
    expect(list).toHaveTextContent("주: 서버의 안내 하나주: 서버의 안내 둘");
    const go = (name: string) => userEvent.click(within(list).getByRole("button", { name }));
    const left = (id: string) => within(document.getElementById(id)!.closest("figure, section, article") as HTMLElement).getAllByTestId("number-left").map((x) => x.textContent);
    await go("<표 1-1> 막힘 건수");
    await waitFor(() => expect(document.getElementById("b-t1")).toHaveFocus());
    expect(left("b-t1")).toEqual(["주: 서버의 안내 하나", "주: 서버의 안내 둘"]);
    expect(left("b-f1")).toEqual(["주: 그림의 안내"]);
    await go("1. 목적");
    await waitFor(() => expect(document.getElementById("b-s1")).toHaveFocus());
    expect(left("b-s1")[0]).toBe("제목에 고르지 않은 숫자가 있습니다. 직접 고쳐 주십시오. 남은 값 9건");
    await go("제2장 결론");
    await waitFor(() => expect(document.getElementById("b-c2")).toHaveFocus());
    expect(left("b-c2")).toEqual(["제목에 고르지 않은 숫자가 있습니다. 직접 고쳐 주십시오. 남은 값 15건 · 고른 값 12건"]);
    await go("표지 제목 — 지어낸 점검 연구");
    await waitFor(() => expect(document.getElementById("b-front")).toHaveFocus());
    expect(left("b-front")).toEqual(["표지 제목에 고르지 않은 숫자가 있습니다. 직접 고쳐 주십시오. 남은 값 52건 · 고른 값 49건"]);
  });
  it("본문을 접어 두었어도 자리를 누르면 펴지고 그 자리로 간다", async () => {
    open({ ...chosen("12건", { left: [] }), ...notices });
    const list = within(await box()).getByTestId("outside-text");
    const fold = within(await step("body")).getByRole("button", { name: "5. 본문 읽기" });
    await userEvent.click(fold);
    expect(fold).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(within(list).getByRole("button", { name: "1. 목적" }));
    expect(fold).toHaveAttribute("aria-expanded", "true");
    await waitFor(() => expect(document.getElementById("b-s1")).toHaveFocus());
  });
  it("표·제목의 안내는 갈린 숫자가 모두 정리돼도 남으면 보이고, 없거나 옛 서버면 없다. [확인했습니다]는 안내를 표의 주석으로 저장하지 않는다", async () => {
    const first = open({ ...OWN, ...notices, number_conflicts: [] });
    expect(within(await box()).getByTestId("outside-text")).toBeInTheDocument();
    first.unmount();
    const second = open({ ...OWN, number_conflicts: [] });
    expect(await box()).toHaveTextContent("자료끼리 다른 숫자를 찾지 못했습니다.");
    expect(screen.queryByTestId("outside-text")).toBeNull();
    second.unmount();
    const reason = "자료마다 다른 숫자입니다. 어느 숫자가 맞는지 골라 주십시오.";
    const { calls } = open({ ...withBlocks([{ ...para("p1", "막힘은 15건이다.", []), checks: [{ text: "막힘은 15건이다.", reason }] }]), ...notices });
    const body = await showPart("제1장 서론");
    expect(within(body).getByText(reason)).toBeInTheDocument();
    await userEvent.click(within(body).getByRole("button", { name: /^확인했습니다/ }));
    await waitFor(() => expect(sent(calls, "PUT", AT)).toHaveLength(1));
    expect(String(sent(calls, "PUT", AT)[0]!.init!.body)).not.toContain("서버의 안내");
  });
  it("쓰는 동안에는 고를 수 없지만 원문은 볼 수 있고 Esc 로 닫는다", async () => {
    open(OWN, { ...WRITING, [`${AT}/sources/src1/blocks/b0003`]: PIECE });
    const checks = await step("checks");
    const at = await box();
    await within(at).findByText("쓰는 동안에는 고를 수 없습니다.");
    await userEvent.click(within(checks).getByRole("button", { name: "4. 확인할 것" }));
    for (const r of within(at).getAllByRole("radio")) expect(r).toBeDisabled();
    for (const c of within(screen.getByTestId("check-found")).getAllByRole("checkbox")) expect(c).toBeDisabled();
    expect(within(screen.getByTestId("check-found")).getAllByRole("button", { name: /^원문 보기/ })[0]).toBeEnabled();
    const link = within(at).getByRole("button", { name: "원문 보기 12건 [1, 4쪽]" });
    await userEvent.click(link);
    const pane = await screen.findByTestId("source-pane");
    expect(await within(pane).findByText("원문의 구절")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByTestId("source-pane")).toBeNull();
    expect(link).toHaveFocus();
  });
  it("거절되면 까닭을 보이고, 고른 것은 남으며, 문서와 진행 상태를 새로 읽는다", async () => {
    const { calls } = open(OWN, { [PUT]: () => problem(409, "지금 쓰는 중입니다.") });
    const at = await box();
    await userEvent.click(within(at).getByRole("radio", { name: "15건" }));
    const before = [reads(calls, AT), reads(calls, `${AT}/progress`)];
    await userEvent.click(within(at).getByRole("button", { name: "이 숫자로 — 막힘 건수" }));
    expect(await within(at).findByText("지금 쓰는 중입니다.")).toBeInTheDocument();
    expect(within(at).getByRole("radio", { name: "15건" })).toBeChecked();
    await waitFor(() => expect([reads(calls, AT), reads(calls, `${AT}/progress`)]).toEqual(before.map((n) => n + 1)));
  });
});

describe("찾은 값과 알림", () => {
  it("지금 적힌 값을 함께 보이고, 그 사이 없어진 값은 보내지 않는다", async () => {
    let found = OWN.found;
    const { calls, qc } = open(OWN, { [AT]: () => ({ final_report: { ...OWN, found } }), [`${AT}/found`]: { final_report: OWN } });
    const box = await screen.findByTestId("check-found");
    expect(box).toHaveTextContent("지금 적힌 값: (빈칸)");
    for (const c of within(box).getAllByRole("checkbox")) await userEvent.click(c);
    found = [OWN.found[1]!];
    await act(() => qc.invalidateQueries());
    await waitFor(() => expect(within(box).getAllByRole("checkbox")).toHaveLength(1));
    await userEvent.click(within(box).getByRole("button", { name: "고른 값 넣기" }));
    await waitFor(() => expect(bodyOf(sent(calls, "POST", `${AT}/found`)[0]).accept).toEqual(["f-2"]));
  });
  it("종류마다 건수를 보이고 어느 것도 접어 숨기지 않는다. 없어진 그림은 그 문단으로 간다", async () => {
    const missing: Missing[] = [...OWN.missing, { ...OWN.missing[1]!, kind: "text", name: "", reason: "이름 없는 안내" }];
    open({ ...OWN, missing });
    const box = await screen.findByTestId("check-missing");
    expect(within(box).getAllByRole("heading", { level: 4 }).map((h) => h.textContent)).toEqual(["장 1건", "글·자료 1건", "그림 1건"]);
    expect(box.querySelector("details")).toBeNull();
    expect(within(box).getByText("이름 없는 안내")).toBeVisible();
    await userEvent.click(within(box).getByRole("button", { name: "자리로 가기" }));
    await waitFor(() => expect(document.getElementById("b-p1")).toHaveFocus());
  });
  it("출처 점검 — 세 가지를 서버가 센 수로 보이고, 본문이 바뀌면 다시 점검하라고 한다", async () => {
    let version = 9;
    const copied = [{ paragraph: "p2", where: "s1", text: "원문과 같은 구절" }];
    const mismatched = [{ paragraph: "p1", where: "s1", text: "출처와 다른 글" }];
    const { qc } = open(OWN, { [AT]: () => ({ final_report: { ...OWN, version } }), [`${AT}/progress`]: () => ({ job: null, version }), [`${AT}/check`]: { ...CHECK, copied, copied_count: 8, mismatched, mismatched_count: 6 } });
    const box = await screen.findByTestId("check-citations");
    await userEvent.click(within(box).getByRole("button", { name: "출처 점검하기" }));
    expect(await within(box).findByText("원문과 같은데 인용 표시가 없는 구절 8곳")).toBeInTheDocument();
    expect(box).toHaveTextContent("원문과 같은 구절");
    expect(box).toHaveTextContent("맞지 않을 수 있는 문단 6곳");
    expect(box).toHaveTextContent("출처와 다른 글");
    version = 10;
    await act(() => qc.invalidateQueries());
    expect(await within(box).findByText("본문이 바뀌었습니다. 다시 점검해 주십시오.")).toBeInTheDocument();
    expect(within(box).queryByRole("status")).toBeNull();
  });
  it("지운 뒤 초점은 다음 글로, 남은 것이 없으면 다음 묶음으로 간다", async () => {
    const lost = (ids: string[]) => ids.map((id) => ({ id, title: `옛 ${id}`, text: "글" }));
    open({ ...OWN, displaced: lost(["x-1", "x-2"]) }, { [`${AT}/displaced/x-1`]: { final_report: { ...OWN, version: 6, displaced: lost(["x-2"]) } }, [`${AT}/displaced/x-2`]: { final_report: { ...OWN, version: 7 } } });
    for (const [id, next] of [["x-1", "displaced-x-2"], ["x-2", "check-numbers"]]) {
      await userEvent.click(await screen.findByRole("button", { name: `지우기 — 옛 ${id}` }));
      expect(screen.getByRole("button", { name: "그대로 두기" })).toHaveFocus();
      await userEvent.click(screen.getByRole("button", { name: "정말 지우기" }));
      await waitFor(() => expect(document.getElementById(next!)).toHaveFocus());
    }
  });
});

describe("그 밖", () => {
  it("뺀 자료의 출처는 묻지 않고 까닭을 말한다", async () => {
    const { calls } = open({ ...OWN, sources: [OWN.sources[1]!] });
    await userEvent.click(within(await showPart("제1장 서론")).getByRole("button", { name: "원문 보기 [1, 4쪽]" }));
    expect(await screen.findByTestId("source-pane")).toHaveTextContent("뺀 자료라 원문을 볼 수 없습니다.");
    expect(calls.filter((c) => c.url.includes("/blocks/"))).toHaveLength(0);
  });
  it("끊긴 숫자 작업은 숫자 작업으로 잇고, 멈추는 중에는 다시 누를 수 없다", async () => {
    const { calls, unmount } = open(OWN, { [`${AT}/progress`]: { job: job({ kind: "numbers", status: "stopped", current: "" }), version: 5 }, [`${AT}/ai/numbers`]: { job: job({ kind: "numbers" }) } });
    await userEvent.click(await screen.findByRole("button", { name: "이어서 쓰기" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/ai/numbers`)).toHaveLength(1));
    expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(0);
    unmount();
    open(OWN, { [`${AT}/progress`]: { job: job({ status: "stopping" }), version: 5 } });
    expect(await screen.findByRole("button", { name: "멈추기" })).toBeDisabled();
  });
  it("별지 제6호와 다르다는 서버의 설명, 다시 읽다 실패해도 보던 것은 그대로", async () => {
    let fail = false;
    const { qc } = open(OWN, { [AT]: () => (fail ? Promise.reject(new TypeError("Load failed")) : { final_report: OWN }) });
    expect(await screen.findByText(ABOUT.about)).toBeInTheDocument();
    fail = true;
    await act(() => qc.invalidateQueries());
    expect(await screen.findByText("서버에 연결할 수 없습니다.")).toBeInTheDocument();
    expect(screen.getByTestId("step-body")).toBeInTheDocument();
  });
  it("한글 파일을 받은 뒤 한 줄 평가를 묻는다", async () => {
    open(OWN, { [`${AT}/hwpx`]: () => new Response("x") });
    await userEvent.click(within(await step("file")).getByRole("button", { name: "한글 파일 내려받기" }));
    await waitFor(() => expect(takeRating()).toEqual({ source: "doc", id: ID }));
  });
});
