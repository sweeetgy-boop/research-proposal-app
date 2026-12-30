/** 연구보고서(최종보고서) 화면 (ADR 0140) — 서버의 값을 그대로 보이는지, 사람이 정한 것만 보내는지. */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, type MockRoute, problem, renderWithProviders } from "@/test/utils";
import type { OwnView, ReportView } from "./api";
import { addChapter, draftOf, looseObjects, placeObject, placeUnit, planOf, removeSpot, spotOfUnit, UNUSED, withNumbers } from "./model";
import ProjectPanel from "./ProjectPanel";
import ReportScreen from "./ReportScreen";
import { ABOUT, CHECK, FRESH, ID, job, OUTLINE, OWN, PIECE, PROJECT, SHARED } from "./testData";

const AT = `/v1/final-reports/${ID}`;
beforeEach(() => {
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
    await waitFor(() => expect(bodyOf(sent(calls, "PUT", `${AT}/numbers/n1`)[0])).toEqual({ base_version: 5, value: "15건" }));
    expect(await within(box).findByText("아직 본문에 들어가지 않았습니다.")).toBeInTheDocument();
    expect(within(box).getByText("아직 본문에 넣지 않은 숫자 1개")).toBeInTheDocument();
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
