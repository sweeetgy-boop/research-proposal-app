/** 연구보고서(최종보고서) 화면 (ADR 0140) — 서버의 값을 그대로 보이는지, 사람이 정한 것만 보내는지. */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, type MockRoute, problem, renderWithProviders } from "@/test/utils";
import type { OwnView, ReportView } from "./api";
import { addChapter, draftOf, looseObjects, piecesOf, placeObject, placeUnit, planOf, removeSpot, spotOfUnit, UNUSED, withNumbers } from "./model";
import ProjectPanel from "./ProjectPanel";
import { keptOutlines } from "./keptOutlines";
import ReportScreen from "./ReportScreen";
import { ABOUT, CHECK, FRESH, ID, job, OUTLINE, OWN, PIECE, PROJECT, SHARED } from "./testData";

const AT = `/v1/final-reports/${ID}`;
beforeEach(() => {
  keptOutlines.clear();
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
afterEach(() => {
  vi.useRealTimers();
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
  return { ...mock, ...renderWithProviders(<ReportScreen />, { route: `/final-reports/${ID}`, path: "/final-reports/:docId" }) };
}
const sent = (calls: { url: string; init?: RequestInit }[], method: string, path: string) => calls.filter((c) => c.init?.method === method && c.url.startsWith(path));
const bodyOf = (c: { init?: RequestInit } | undefined) => JSON.parse(String(c?.init?.body)) as Record<string, unknown>;
const step = (id: string) => screen.findByTestId(`step-${id}`);

describe("목차 옮기기", () => {
  const draft = draftOf(OUTLINE)!;
  it("뺀 장의 자료는 쓰지 않는 자료에 남는다", () => {
    expect(removeSpot(draft, "c2").unused).toEqual(["u3", "u2"]);
    expect(removeSpot(draft, "a1").unused).toEqual(["u3", "u4"]);
  });
  it("자료는 한 자리에만 있다", () => {
    const next = placeUnit(draft, "u2", "s3");
    expect(next.chapters[1]!.sections.map((s) => s.units)).toEqual([[], ["u2"]]);
    expect(spotOfUnit(placeUnit(next, "u2", UNUSED), "u2")).toBe(UNUSED);
  });
  it("새 장은 결론 앞에, 번호 없이 보낸다. 화면의 key 는 보내지 않는다", () => {
    const plan = planOf(addChapter(draft));
    expect(plan.chapters.map((c) => [c.id, c.role])).toEqual([["c1", "intro"], ["c2", "body"], ["", "body"], ["c3", "conclusion"]]);
    expect(JSON.stringify(plan)).not.toContain('"key"');
  });
  it("쓰지 않는 자료의 그림은 그 자료 밑에만, 자료를 옮기면 함께 빠진다", () => {
    expect(looseObjects(draft, OUTLINE)).toEqual([]);
    const lost = { ...OUTLINE, units: OUTLINE.units.map((u) => ({ ...u, objects: [] })) };
    expect(looseObjects(draft, lost)).toEqual(["o2"]);
    expect(looseObjects(placeObject(draft, "o2", "s3"), lost)).toEqual([]);
  });
  it("가리킨 표가 없으면 번호를 지어내지 않는다", () => {
    expect(withNumbers("{{표:t9}} 참고", new Map())).toBe("(지워진 표) 참고");
  });
});

describe("과제 폴더 패널", () => {
  const project = { id: PROJECT, title: "지어낸 과제", documents: [{ doc_id: ID, kind: "final_report", title: "지난 보고서" }, { doc_id: "d-bbbbbbbbbbbb", kind: "report", title: "별지 보고서" }] };
  it("서버의 설명을 보이고, 고른 종류·분야로 만든다 (axe 0)", async () => {
    const { calls } = mockFetch({ "/v1/final-reports/about": ABOUT, "/v1/final-reports": { final_report: FRESH } });
    const { container } = renderWithProviders(<ProjectPanel project={project} />);
    expect(await screen.findByText(ABOUT.about)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "열기 — 지난 보고서" })).toHaveAttribute("href", `/final-reports/${ID}`);
    expect(screen.queryByText("별지 보고서")).toBeNull();
    await expectNoA11yViolations(container);
    await userEvent.selectOptions(screen.getByLabelText("종류"), "interim");
    await userEvent.selectOptions(screen.getByLabelText("분야"), "management");
    await userEvent.click(screen.getByRole("button", { name: "연구보고서(최종보고서) 만들기" }));
    await waitFor(() => expect(sent(calls, "POST", "/v1/final-reports?")).toHaveLength(1));
    const post = sent(calls, "POST", "/v1/final-reports?")[0];
    expect(post?.url).toContain(`project_id=${PROJECT}`);
    expect(bodyOf(post)).toEqual({ title: "지어낸 과제", report_kind: "interim", field: "management" });
  });
  it("공용 계정에는 단추를 숨기지 않고 까닭을 보인다", async () => {
    setSession("c1", "guest", "공용");
    mockFetch({ "/v1/final-reports/about": ABOUT });
    renderWithProviders(<ProjectPanel project={project} />);
    expect(screen.getByRole("button", { name: "연구보고서(최종보고서) 만들기" })).toBeDisabled();
    expect(screen.getByText("사번 계정에서 쓸 수 있습니다.")).toBeInTheDocument();
  });
});

describe("자료", () => {
  it("여러 파일을 끌어 놓으면 하나씩 읽고, 거절 까닭은 서버의 글 그대로", async () => {
    let going = 0;
    let most = 0;
    const { calls } = open(FRESH, {
      [`${AT}/files`]: async () => {
        going += 1;
        most = Math.max(most, going);
        await new Promise((r) => setTimeout(r, 5));
        going -= 1;
        return sent(calls, "POST", `${AT}/files`).length === 1 ? problem(422, "스캔한 문서라 글자를 읽을 수 없습니다.") : { final_report: { ...FRESH, version: 2, sources: OWN.sources } };
      },
    });
    const zone = await screen.findByTestId("drop-zone");
    // 두 번에 나눠 놓아도 한 번에 하나씩
    fireEvent.drop(zone, { dataTransfer: { files: [new File(["1"], "스캔.docx")] } });
    fireEvent.drop(zone, { dataTransfer: { files: [new File(["2"], "나.docx")] } });
    expect(await screen.findByText(/올리지 못했습니다 — 스캔한 문서라 글자를 읽을 수 없습니다\./)).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "올린 자료" });
    expect(within(list).getByText("그림 1개를 옮기지 못했습니다.")).toBeInTheDocument();
    expect(within(list).getByText(/32쪽 · 표 2개 · 그림 1개/)).toBeInTheDocument();
    expect(within(list).getByText(/쪽을 알 수 없는 파일/)).toBeInTheDocument();
    expect(most).toBe(1);
    expect(sent(calls, "POST", `${AT}/files`).map((c) => decodeURIComponent(c.url.split("name=")[1]!))).toEqual(["스캔.docx", "나.docx"]);
  });
  it("너무 큰 파일은 보내지 않는다", async () => {
    const { calls } = open({ ...FRESH, limits: { ...FRESH.limits, max_file_bytes: 1024 * 1024 } });
    const big = new File([new Uint8Array(1024 * 1024 + 1)], "큰.hwpx");
    fireEvent.drop(await screen.findByTestId("drop-zone"), { dataTransfer: { files: [big] } });
    expect(await screen.findByText(/파일 하나는 1MB까지/)).toBeInTheDocument();
    expect(sent(calls, "POST", `${AT}/files`)).toHaveLength(0);
  });
});

describe("목차", () => {
  const ready: OwnView = { ...FRESH, version: 2, sources: OWN.sources };
  it("제안을 고쳐 [이 목차로 쓰기]를 눌러야 저장하고 쓴다 (axe 0)", async () => {
    const { calls, container } = open(ready, {
      [`${AT}/outline`]: (init?: RequestInit) => (init?.method === "PUT" ? { final_report: { ...ready, version: 3, outline_ready: true } } : { outline: OUTLINE }),
      [`${AT}/ai/write`]: { job: job({ status: "queued" }) },
    });
    const outline = await step("outline");
    const unused = await within(outline).findByTestId("unused");
    expect(unused).toHaveTextContent("남은 글");
    expect(unused).toHaveTextContent("남은 그림");
    await expectNoA11yViolations(container);
    expect(within(outline).getByLabelText("장 이름 1")).toHaveAttribute("readonly");
    await userEvent.click(within(outline).getByRole("button", { name: "아래로 — 분석" }));
    await userEvent.type(within(outline).getByLabelText("장 이름 2"), " 분석");
    await userEvent.click(within(unused).getByRole("button", { name: "자료 옮기기 — 남은 글" }));
    await userEvent.selectOptions(screen.getByLabelText("자리"), "s3");
    await userEvent.click(screen.getByRole("button", { name: "여기로 옮기기" }));
    expect(within(outline).getByTestId("unused")).toHaveTextContent("없습니다.");
    expect(calls.filter((c) => c.init?.method === "PUT" || c.init?.method === "POST")).toHaveLength(0);
    await userEvent.click(within(outline).getByRole("button", { name: "이 목차로 쓰기" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(1));
    const put = bodyOf(sent(calls, "PUT", `${AT}/outline`)[0]) as { base_version: number; plan: { chapters: { title: string; sections: { id: string; units: string[] }[] }[] } };
    expect(put.base_version).toBe(2);
    expect(put.plan.chapters[1]!.title).toBe("원인 분석");
    expect(put.plan.chapters[1]!.sections.map((s) => [s.id, s.units])).toEqual([["s3", ["u3"]], ["s2", ["u2"]]]);
  });
  it("서버가 목차를 거절하면 까닭을 보이고 쓰지 않으며 고친 것이 남는다", async () => {
    const { calls } = open(ready, {
      [`${AT}/outline`]: (init?: RequestInit) => (init?.method === "PUT" ? problem(422, "장 제목을 적어 주십시오.") : { outline: OUTLINE }),
    });
    const outline = await step("outline");
    await userEvent.clear(await within(outline).findByLabelText("장 이름 2"));
    await userEvent.click(within(outline).getByRole("button", { name: "이 목차로 쓰기" }));
    expect(await within(outline).findByText("장 제목을 적어 주십시오.")).toBeInTheDocument();
    expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(0);
    expect(within(outline).getByLabelText("장 이름 2")).toHaveValue("");
  });
  it("고치던 목차가 있으면 다시 제안받기 전에 묻는다", async () => {
    const { calls } = open(ready, { [`${AT}/ai/outline`]: { outline: OUTLINE } });
    const outline = await step("outline");
    await userEvent.type(await within(outline).findByLabelText("장 이름 2"), "x");
    await userEvent.click(within(outline).getByRole("button", { name: "목차 다시 제안받기" }));
    expect(sent(calls, "POST", `${AT}/ai/outline`)).toHaveLength(0);
    await userEvent.click(within(outline).getByRole("button", { name: "바꾸기" }));
    await waitFor(() => expect(within(outline).getByLabelText("장 이름 2")).toHaveValue("원인"));
  });
});

describe("쓰기", () => {
  it("서버의 진행률과 장 상태, 멈추기. 쓰는 동안 자료·목차·숫자는 잠긴다", async () => {
    const { calls } = open(OWN, { [`${AT}/progress`]: { job: job(), version: 5 }, [`${AT}/stop`]: { job: job({ status: "stopping" }) } });
    const write = await step("write");
    expect(await within(write).findByRole("progressbar")).toHaveAttribute("aria-valuenow", "47");
    expect(within(write).getByRole("status")).toHaveTextContent("쓰는 중 — 제2장 결론");
    expect(within(write).getByText(/화면을 닫아도 계속 씁니다/)).toBeInTheDocument();
    expect(within(write).getByTestId("chapter-c2")).toHaveTextContent("쓰는 중");
    expect(within(write).queryByRole("button", { name: /이 장만 쓰기/ })).toBeNull();
    expect(document.querySelector("input[type=file]")).toBeDisabled();
    expect(document.querySelector("input[type=radio]")).toBeDisabled();
    await userEvent.click(within(write).getByRole("button", { name: "멈추기" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/stop`)).toHaveLength(1));
  });
  it("끊긴 작업은 스스로 잇지 않고 [이어서 쓰기]로만 잇는다", async () => {
    const { calls } = open(OWN, { [`${AT}/progress`]: { job: job({ status: "interrupted", current: "", message: "도중에 끊겼습니다." }), version: 5 }, [`${AT}/ai/write`]: { job: job() } });
    const write = await step("write");
    expect(await within(write).findByText("중단됐습니다")).toBeInTheDocument();
    expect(within(write).getByText("도중에 끊겼습니다.")).toBeInTheDocument();
    expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(0);
    await userEvent.click(within(write).getByRole("button", { name: "이어서 쓰기" }));
    await waitFor(() => expect(bodyOf(sent(calls, "POST", `${AT}/ai/write`)[0])).toEqual({ chapters: null }));
  });
  it("장 하나를 다시 쓰는 것은 확인을 받고, 건너뛴 장·못 쓴 장을 말한다", async () => {
    const { calls } = open(OWN, { [`${AT}/progress`]: { job: job({ status: "done", current: "", skipped: ["c1"], failed: ["c2"] }), version: 5 }, [`${AT}/ai/write`]: { job: job() } });
    const write = await step("write");
    await waitFor(() => expect(within(write).getByTestId("chapter-c1")).toHaveTextContent("직접 고친 글이 있어 그대로 둠"));
    expect(within(write).getByTestId("chapter-c2")).toHaveTextContent("쓰지 못함");
    await userEvent.click(within(write).getByRole("button", { name: "이 장만 쓰기 — 제1장 서론" }));
    expect(sent(calls, "POST", `${AT}/ai/write`)).toHaveLength(0);
    expect(within(write).getByRole("alertdialog")).toHaveTextContent("이 장을 새로 씁니다. 직접 고친 글과 표는 지워지지 않고 '자리를 잃은 글'에 남으며, 이전 판으로 되돌릴 수 있습니다.");
    await userEvent.click(within(write).getByRole("button", { name: "쓰기" }));
    await waitFor(() => expect(bodyOf(sent(calls, "POST", `${AT}/ai/write`)[0])).toEqual({ chapters: ["c1"] }));
  });
  it("쓰는 동안 다시 묻고, 새 버전이면 본문을 새로 읽고, 끝나면 멈춘다", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let n = 0;
    const { calls } = open(OWN, { [`${AT}/progress`]: () => ((n += 1) < 3 ? { job: job(), version: 5 } : { job: job({ status: "done", current: "" }), version: 6 }) });
    const reads = () => calls.filter((c) => c.url === AT).length;
    await step("write");
    await waitFor(() => expect(n).toBe(1));
    expect(reads()).toBe(1);
    await act(() => vi.advanceTimersByTimeAsync(4_500));
    expect(n).toBe(3);
    await waitFor(() => expect(reads()).toBe(2));
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(n).toBe(3);
  });
});

describe("확인할 것", () => {
  it("숫자를 미리 고르지 않고 자료마다의 값과 쪽을 나란히 보인다. 고른 값만 보낸다", async () => {
    const { calls } = open(OWN, { [`${AT}/numbers/n1`]: { final_report: { ...OWN, version: 6, numbers_pending: 1, number_conflicts: [{ ...OWN.number_conflicts[0]!, chosen: "15건" }] } }, [`${AT}/ai/numbers`]: { job: job({ kind: "numbers" }) } });
    const box = await screen.findByTestId("check-numbers");
    for (const r of within(box).getAllByRole("radio")) expect(r).not.toBeChecked();
    expect(box).toHaveTextContent("[1, 4쪽]");
    expect(box).toHaveTextContent("[2, 9쪽]");
    expect(within(box).getByRole("button", { name: "고른 숫자로 다시 쓰기" })).toBeDisabled();
    await userEvent.click(within(box).getByRole("radio", { name: "15건" }));
    expect(sent(calls, "PUT", AT)).toHaveLength(0);
    await userEvent.click(within(box).getByRole("button", { name: "이 숫자로 — 막힘 건수" }));
    await waitFor(() => expect(bodyOf(sent(calls, "PUT", `${AT}/numbers/n1`)[0])).toEqual({ base_version: 5, value: "15건" }));
    expect(await within(box).findByText("아직 본문에 들어가지 않았습니다.")).toBeInTheDocument();
    expect(within(box).getByText("다시 쓰거나 살펴볼 문단 1곳")).toBeInTheDocument();
    await userEvent.click(within(box).getByRole("button", { name: "고른 숫자로 다시 쓰기" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/ai/numbers`)).toHaveLength(1));
  });
  it("다른 숫자가 없어졌어도 비워 둔 자리가 남으면 다시 쓸 수 있다", async () => {
    const { calls } = open({ ...OWN, number_conflicts: [], numbers_pending: 2 }, { [`${AT}/ai/numbers`]: { job: job({ kind: "numbers" }) } });
    const box = await screen.findByTestId("check-numbers");
    expect(box).toHaveTextContent("다시 쓰거나 살펴볼 문단 2곳");
    await userEvent.click(within(box).getByRole("button", { name: "고른 숫자로 다시 쓰기" }));
    await waitFor(() => expect(sent(calls, "POST", `${AT}/ai/numbers`)).toHaveLength(1));
  });
  it("찾은 값도 미리 고르지 않는다", async () => {
    const { calls } = open(OWN, { [`${AT}/found`]: { final_report: { ...OWN, version: 6 } } });
    const box = await screen.findByTestId("check-found");
    for (const c of within(box).getAllByRole("checkbox")) expect(c).not.toBeChecked();
    expect(within(box).getByRole("button", { name: "고른 값 넣기" })).toBeDisabled();
    await userEvent.click(within(box).getByRole("checkbox", { name: "2031.1 ~ 2031.12" }));
    await userEvent.click(within(box).getByRole("button", { name: "고른 값 넣기" }));
    await waitFor(() => expect(bodyOf(sent(calls, "POST", `${AT}/found`)[0])).toEqual({ base_version: 5, accept: ["f-1"] }));
  });
  it("옮기지 못한 것을 빠짐없이, 출처 점검은 서버가 센 수로 (axe 0)", async () => {
    const { container } = open(OWN, { [`${AT}/check`]: CHECK });
    const missing = await screen.findByTestId("check-missing");
    for (const m of OWN.missing) {
      expect(missing).toHaveTextContent(m.name);
      expect(missing).toHaveTextContent(m.reason);
    }
    expect(missing).toHaveTextContent("본문이 가리키는 그림이(가) 없어졌습니다.");
    const box = screen.getByTestId("check-citations");
    await userEvent.click(within(box).getByRole("button", { name: "출처 점검하기" }));
    expect(await within(box).findByText("출처 없는 문단 7곳")).toBeInTheDocument();
    expect(within(box).getByText("출처가 없는 글")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/표절|run/i);
    await expectNoA11yViolations(container);
  });
});

describe("본문", () => {
  const show = async (name: string) => {
    const body = await step("body");
    await userEvent.selectOptions(within(body).getByLabelText("볼 곳"), name);
    return within(body).getByTestId("report-part");
  };
  it("번호·인용·빈자리·표를 서버의 값으로 보이고 출처를 누르면 옆에 원문", async () => {
    open(OWN, { [`${AT}/sources/src1/blocks/b0003`]: PIECE });
    const part = await show("제1장 서론");
    expect(within(part).getByText("1. 목적")).toBeInTheDocument();
    expect(part).toHaveTextContent("막힘은 <표 1-1> 와 (지워진 그림) 에 보인다.");
    expect(within(part).getByText("인용")).toBeInTheDocument();
    expect(part).toHaveTextContent("확인 필요");
    expect(within(part).getByRole("columnheader", { name: "연도" })).toHaveAttribute("colspan", "2");
    expect(within(part).getByRole("img", { name: "추이" })).toHaveAttribute("src", `${AT}/images/abc`);
    const link = within(part).getByRole("button", { name: "원문 보기 [1, 4쪽]" });
    await userEvent.click(link);
    const pane = await screen.findByTestId("source-pane");
    expect(await within(pane).findByText("원문의 구절")).toBeInTheDocument();
    expect(pane).toHaveTextContent("첫째 자료");
    expect(pane).toHaveTextContent("4쪽 · 본론");
    await userEvent.click(within(pane).getByRole("button", { name: "원문 닫기" }));
    expect(screen.queryByTestId("source-pane")).toBeNull();
    expect(link).toHaveFocus();
  });
  it("참고문헌은 서버가 준 번호 차례대로, 앞붙이는 서버의 이름표와 (빈칸)", async () => {
    open(OWN);
    const list = await show("참고문헌");
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["1. 먼저 책", "2. 나중 책"]);
    const front = await show("표지와 제출문");
    expect(front).toHaveTextContent("연구기간(빈칸)");
    expect(front).toHaveTextContent("연구책임자 가나다 (지어낸 부서)");
    expect(front).toHaveTextContent("4. 면수31");
    expect(await show("요약문")).toHaveTextContent("연구결과(빈칸)");
  });
});

describe("한글 파일", () => {
  const file = (n: string) => () => new Response("x", { headers: { "x-rra-notices": n, "content-disposition": "attachment; filename=a.hwpx" } });
  it("알림을 서버의 글 그대로 보인다", async () => {
    const { calls } = open(OWN, { [`${AT}/hwpx/notices`]: { notices: [{ message: "차례의 쪽 번호는 어림한 값입니다.", count: 1 }] }, [`${AT}/hwpx`]: file("1") });
    const box = await step("file");
    await userEvent.click(within(box).getByRole("button", { name: "한글 파일 내려받기" }));
    expect(await within(box).findByText("차례의 쪽 번호는 어림한 값입니다.")).toBeInTheDocument();
    expect(calls.filter((c) => c.url === `${AT}/hwpx`)).toHaveLength(1);
  });
});

describe("공유받은 사람", () => {
  it("본문과 출처 글만 — 원문·자료·확인·쓰기가 없고 그 주소를 부르지 않는다 (axe 0)", async () => {
    // 공유 응답의 참고문헌 id 는 저장된 번호가 아니라 차례다 — 본문의 목록과 이으면 글이 뒤바뀐다
    const numbers = SHARED.numbers.map((n) => ("text" in n ? { ...n, id: n.id === "r2" ? "r1" : "r2" } : n));
    const { calls, container } = open({ ...SHARED, numbers });
    await userEvent.selectOptions(await screen.findByLabelText("볼 곳"), "제1장 서론");
    expect(screen.getByText("[1, 4쪽]")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /원문/ })).toBeNull();
    await userEvent.selectOptions(screen.getByLabelText("볼 곳"), "참고문헌");
    expect(within(screen.getByTestId("report-part")).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["1. 먼저 책", "2. 나중 책"]);
    expect(screen.queryByRole("button", { name: /숫자 고르기|알림 먼저 보기/ })).toBeNull();
    for (const id of ["sources", "outline", "write", "checks"]) expect(screen.queryByTestId(`step-${id}`)).toBeNull();
    expect(calls.map((c) => c.url).filter((u) => u.startsWith(AT) && u !== AT)).toEqual([]);
    await expectNoA11yViolations(container);
  });
});

describe("원문과 견주어 볼 문장", () => {
  const TEXT = "앞 문장이다. 막힘은 {{표:t1}} 에서 줄지 않았다. 뒤 문장이다.";
  const check = { text: "막힘은 {{표:t1}} 에서 줄지 않았다.", reason: "원문과 견주어 보십시오 — 부정 표현이 다릅니다." };
  const other = { text: "뒤 문장이다.", reason: "숫자가 다릅니다." };
  const viewWith = (checks: { text: string; reason: string }[]): OwnView => {
    const [c1, c2] = OWN.report.chapters;
    const [s1] = c1!.sections;
    const blocks = s1!.blocks.map((b) => (b.id === "p1" && b.kind === "paragraph" ? { ...b, text: TEXT, bold: ["막힘", "문장"], checks } : b));
    return { ...OWN, checks_pending: 41, report: { ...OWN.report, chapters: [{ ...c1!, sections: [{ ...s1!, blocks }] }, c2!] } };
  };
  it("나눠도 글은 그대로이고 굵은 구절은 한 번만. 글에 없는 문장은 표시하지 않는다", () => {
    const pieces = piecesOf({ text: TEXT, bold: ["막힘", "문장"], checks: [other, check, { text: "없는 글", reason: "" }] });
    expect(pieces.map((p) => p.text).join("")).toBe(TEXT);
    expect(pieces.map((p) => [p.check?.text ?? null, p.bold])).toEqual([[null, ["문장"]], [check.text, ["막힘"]], [null, []], [other.text, []]]);
  });
  it("서버가 센 남은 수에서 그 문장으로 가고, 까닭·원문을 보고 [확인했습니다]를 누르면 그 표시만 빼서 저장한다 (axe 0)", async () => {
    const view = viewWith([check, other]);
    const { calls, container } = open(view, {
      [`${AT}/sources/src1/blocks/b0003`]: PIECE,
      [AT]: (init?: RequestInit) => ({ final_report: init?.method === "PUT" ? { ...viewWith([other]), version: 6, checks_pending: 40 } : view }),
    });
    const pending = await screen.findByTestId("checks-pending");
    expect(pending).toHaveTextContent("41곳 남았습니다");
    await userEvent.click(within(pending).getByRole("button", { name: "그 문장으로 가기" }));
    const box = await screen.findByTestId("checked-p1");
    const marks = box.querySelectorAll("mark");
    expect([...marks].map((m) => m.textContent)).toEqual(["견주어 볼 문장: 막힘은 <표 1-1> 에서 줄지 않았다.", "견주어 볼 문장: 뒤 문장이다."]);
    expect(marks[0]!.querySelector("svg")).not.toBeNull();
    expect(box).toHaveTextContent(check.reason);
    await expectNoA11yViolations(container);
    await userEvent.click(within(box).getAllByRole("button", { name: /^견주어 볼 원문 보기/ })[0]!);
    expect(await within(await screen.findByTestId("source-pane")).findByText("원문의 구절")).toBeInTheDocument();
    await userEvent.click(within(box).getAllByRole("button", { name: /^확인했습니다/ })[0]!);
    await waitFor(() => expect(screen.getByTestId("checks-pending")).toHaveTextContent("40곳"));
    const puts = sent(calls, "PUT", AT);
    expect(puts).toHaveLength(1);
    // 표시 하나 말고는 받은 내용 그대로
    expect(bodyOf(puts[0])).toEqual({ base_version: 5, content: JSON.parse(JSON.stringify(viewWith([other]).report)) });
    expect(screen.queryByText(check.reason)).toBeNull();
  });
  it("표시가 없으면 안내도 없고, 쓰는 동안에는 누를 수 없다", async () => {
    const { unmount } = open(OWN);
    await step("body");
    expect(screen.queryByTestId("checks-pending")).toBeNull();
    unmount();
    open(viewWith([check]), { [`${AT}/progress`]: { job: job(), version: 5 } });
    await userEvent.click(await screen.findByRole("button", { name: "그 문장으로 가기" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /^확인했습니다/ })).toBeDisabled());
  });
});

describe("자리를 잃은 글", () => {
  const lost: OwnView = { ...OWN, displaced: [{ id: "x-1", title: "제2장 옛 제목", text: "직접 고친 글\n가 | 나" }] };
  it("제목과 글을 남겨 보이고 복사한다. 지우기는 한 번 더 묻는다 (axe 0)", async () => {
    const { calls, container } = open(lost, { [`${AT}/displaced/x-1`]: { final_report: { ...OWN, version: 6 } } });
    const box = await screen.findByTestId("check-displaced");
    expect(box).toHaveTextContent("자리를 잃은 글");
    expect(box).toHaveTextContent("제2장 옛 제목");
    await expectNoA11yViolations(container);
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, "writeText");
    await user.click(within(box).getByRole("button", { name: "복사 — 제2장 옛 제목" }));
    expect(write).toHaveBeenCalledWith("직접 고친 글\n가 | 나");
    await user.click(within(box).getByRole("button", { name: "지우기 — 제2장 옛 제목" }));
    expect(sent(calls, "DELETE", AT)).toHaveLength(0);
    await user.click(within(box).getByRole("button", { name: "정말 지우기" }));
    await waitFor(() => expect(screen.queryByTestId("check-displaced")).toBeNull());
    expect(sent(calls, "DELETE", `${AT}/displaced/x-1`)).toHaveLength(1);
  });
  it("쓴 글이 아직 없어도 열려 보이고, 목차를 다시 정하기 전에 남는다고 알린다", async () => {
    open({ ...FRESH, sources: OWN.sources, outline_ready: true, displaced: lost.displaced });
    expect(await screen.findByTestId("check-displaced")).toBeVisible();
    expect(await within(await step("outline")).findByText(/직접 고친 글은 지워지지 않습니다/)).toBeInTheDocument();
  });
});

describe("관리자", () => {
  it("다른 사람의 문서는 읽기만 — 쓰기·원문이 없고 그 주소를 부르지 않는다. 직접 고침 표시도 주인에게만", async () => {
    setSession("c1", "admin", "관리자");
    const { calls } = open({ ...SHARED, shared: false });
    expect(await screen.findByText("다른 사람의 문서입니다. 읽기만 할 수 있습니다.")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("볼 곳"), "제1장 서론");
    expect(screen.queryByText("직접 고침")).toBeNull();
    expect(screen.queryByRole("button", { name: /원문|쓰기|숫자|확인했습니다|알림 먼저/ })).toBeNull();
    expect(screen.queryByTestId("step-write")).toBeNull();
    expect(calls.map((c) => c.url).filter((u) => u.startsWith(AT) && u !== AT)).toEqual([]);
  });
  it("주인에게는 직접 고친 표를 알린다", async () => {
    open(OWN);
    const body = await step("body");
    await userEvent.selectOptions(within(body).getByLabelText("볼 곳"), "제1장 서론");
    expect(within(body).getAllByText("직접 고침")).toHaveLength(1);
  });
});

describe("이전 판", () => {
  const versions = [
    { version: 5, saved_at: "2031-01-02T00:00:00+00:00", label: "다시 쓰기" },
    { version: 4, saved_at: "2031-01-01T00:00:00+00:00", label: "다시 쓰기 전" },
  ];
  const show = async (more: Record<string, MockRoute> = {}) => {
    const mock = open(OWN, { [`${AT}/versions`]: { versions }, ...more });
    const box = await step("versions");
    return { ...mock, box };
  };
  const unfold = (box: HTMLElement) => userEvent.click(within(box).getByRole("button", { name: "이전 판" }));
  it("열 때만 읽고, 서버의 이름표를 보이며, 한 번 더 물은 뒤 그 판으로 되돌린다 (axe 0)", async () => {
    const { calls, box, container } = await show({ [`${AT}/restore`]: { final_report: { ...OWN, version: 6, title: "되돌린 제목" } } });
    expect(calls.filter((c) => c.url === `${AT}/versions`)).toHaveLength(0);
    await unfold(box);
    const old = await within(box).findByTestId("version-4");
    expect(old).toHaveTextContent("다시 쓰기 전");
    expect(box).toHaveTextContent("되돌리기도 다시 되돌릴 수 있습니다");
    expect(within(box).getByTestId("version-5")).toHaveTextContent("지금 판");
    expect(within(within(box).getByTestId("version-5")).queryByRole("button")).toBeNull();
    await userEvent.click(within(old).getByRole("button", { name: "이 판으로 되돌리기 — 4판" }));
    expect(sent(calls, "POST", `${AT}/restore`)).toHaveLength(0);
    await expectNoA11yViolations(container);
    await userEvent.click(within(old).getByRole("button", { name: "되돌리기" }));
    expect(await screen.findByRole("heading", { name: "되돌린 제목" })).toBeInTheDocument();
    expect(bodyOf(sent(calls, "POST", `${AT}/restore`)[0])).toEqual({ base_version: 5, version: 4 });
    // 새 판이 생겼으니 목록도 새로 읽는다
    await waitFor(() => expect(calls.filter((c) => c.url === `${AT}/versions`)).toHaveLength(2));
  });
  it("쓰는 동안에는 되돌릴 수 없고, 거절되면 까닭을 보인다", async () => {
    const busy = await show({ [`${AT}/progress`]: { job: job(), version: 5 } });
    await unfold(busy.box);
    await waitFor(() => expect(within(busy.box).getByRole("button", { name: /^이 판으로/ })).toBeDisabled());
    busy.unmount();
    const { box } = await show({ [`${AT}/restore`]: () => problem(409, "다른 창에서 먼저 저장했습니다.") });
    await unfold(box);
    await userEvent.click(await within(box).findByRole("button", { name: /^이 판으로/ }));
    await userEvent.click(within(box).getByRole("button", { name: "되돌리기" }));
    expect(await within(box).findByText("다른 창에서 먼저 저장했습니다.")).toBeInTheDocument();
  });
});
