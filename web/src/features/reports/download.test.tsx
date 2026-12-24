/** 보고서 [한글 파일 내려받기] (ADR 0120) — 단추·받는 중·두 번 누름·실패 문구·빈 보고서·서식 없는 보고서. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { downloadBlob } from "@/features/plans/download";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import ReportPanel from "./ReportPanel";

vi.mock("@/features/plans/download", () => ({ downloadBlob: vi.fn() }));

const PID = "p-aaaaaaaaaaaa";
const RID = "d-dddddddddddd";
const FILE = `/v1/docs/${RID}/hwpx`;
const DOC = { id: RID, version: 3, title: "완료 보고서", form_id: "bylaw_annex06", content: { values: { goal: ["지어낸 목표"] }, report_phase: "final" } };
const NAME = "완료 보고서 한글 파일 내려받기";

const hwpx = (form?: string) =>
  new Response(new Blob(["PK-지어낸"]), {
    status: 200,
    headers: {
      "content-type": "application/hwp+zip",
      "content-disposition": `attachment; filename="bylaw_annex06-20261225.hwpx"; filename*=UTF-8''${encodeURIComponent("연구완료 (중간) 보고서_20261225.hwpx")}`,
      ...(form ? { "x-rra-form": form } : {}),
    },
  });
const coded = (code: string, detail: string) =>
  new Response(JSON.stringify({ type: "about:blank", title: "오류", status: 409, detail, code }), { status: 409, headers: { "content-type": "application/problem+json" } });

function open(routes: Record<string, unknown>, doc: unknown = DOC) {
  const f = mockFetch({ [`/v1/docs/${RID}`]: { doc }, ...routes });
  const view = renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
  return { ...f, ...view, asked: () => f.calls.filter((c) => c.url === FILE).length };
}
const row = () => screen.findByRole("list", { name: "붙인 보고서" });

beforeEach(() => {
  setSession("c1", "staff", "직원");
  vi.mocked(downloadBlob).mockClear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("보고서 한글 파일 내려받기", () => {
  it("누르면 서버가 준 이름으로 받고, 양식 원본을 채운 파일임을 알린다 (axe 0)", async () => {
    const f = open({ [FILE]: () => hwpx("original") });
    await userEvent.click(await screen.findByRole("button", { name: NAME }));
    expect(await screen.findByText(/^양식 원본의 칸을 채운 한글 파일을 내려받았습니다\./)).toHaveTextContent(
      "글이 긴 칸은 한/글에서 한 쪽을 넘는 부분이 보이지 않을 수 있으니 열어서 확인해 주십시오.",
    );
    expect(downloadBlob).toHaveBeenCalledTimes(1);
    expect(vi.mocked(downloadBlob).mock.calls[0]![1]).toBe("연구완료 (중간) 보고서_20261225.hwpx");
    expect(f.asked()).toBe(1);
    expect(screen.queryByText(/빈 양식/)).toBeNull();
    await expectNoA11yViolations(f.container);
  });

  it("원본이 없는 서버의 정리본이면 그렇게 알리고, 머리글이 없으면 단정하지 않는다", async () => {
    const answers = [hwpx("outline"), hwpx()];
    open({ [FILE]: () => answers.shift() });
    const button = await screen.findByRole("button", { name: NAME });
    await userEvent.click(button);
    expect(await screen.findByText(/서버에 양식 원본이 없어 항목 정리본으로 내려받았습니다/)).toBeInTheDocument();
    expect(screen.queryByText(/글이 긴 칸은/)).toBeNull();
    await userEvent.click(button);
    expect(await screen.findByText("한글 파일을 내려받았습니다.")).toBeInTheDocument();
    expect(screen.queryByText(/정리본/)).toBeNull();
  });

  it("받는 동안 표시하고 단추를 잠근다 — 연달아 눌러도 요청은 하나, 끝나면 다시 누를 수 있다", async () => {
    let answer!: (r: Response) => void;
    const f = open({ [FILE]: () => new Promise<Response>((r) => (answer = r)) });
    const button = await screen.findByRole("button", { name: NAME });
    button.click();
    button.click(); // 화면이 다시 그려지기 전의 두 번째 누름
    await waitFor(() => expect(button).toBeDisabled());
    expect(button).toHaveTextContent("만드는 중…");
    expect(screen.getByTestId("report-download-status")).toHaveTextContent("한글 파일을 만드는 중…");
    await userEvent.click(button);
    expect(f.asked()).toBe(1);
    answer(hwpx("original"));
    await waitFor(() => expect(button).toBeEnabled());
    expect(downloadBlob).toHaveBeenCalledTimes(1);
    await userEvent.click(button);
    expect(f.asked()).toBe(2);
  });

  it("양식에서 칸을 못 찾으면 어느 항목인지와 할 일을 보이고, 다시 받으면 지운다", async () => {
    const answers = [coded("form_fill_incomplete", "양식 원본에서 칸을 찾지 못한 항목이 있습니다: 2. 연구목표"), hwpx("original")];
    open({ [FILE]: () => answers.shift() });
    const button = await screen.findByRole("button", { name: NAME });
    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("칸을 찾지 못한 항목이 있습니다: 2. 연구목표");
    expect(screen.getByText(/적은 내용은 그대로 남아 있습니다/)).toBeInTheDocument();
    expect(downloadBlob).not.toHaveBeenCalled();
    expect(button).toBeEnabled();
    await userEvent.click(button);
    expect(await screen.findByText(/칸을 채운 한글 파일을 내려받았습니다/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("그 밖의 실패는 서버 문구 그대로 — 만들지 못함·잠긴 문서", async () => {
    const answers = [problem(409, "한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오."), coded("doc_locked", "지어낸 잠김 안내입니다.")];
    open({ [FILE]: () => answers.shift() });
    const button = await screen.findByRole("button", { name: NAME });
    await userEvent.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("한글 파일을 만들지 못했습니다. 관리자에게 알려 주십시오.");
    expect(screen.queryByText(/적은 내용은 그대로/)).toBeNull();
    await userEvent.click(button);
    expect(await screen.findByText("지어낸 잠김 안내입니다.")).toBeInTheDocument();
    expect(downloadBlob).not.toHaveBeenCalled();
  });

  it("내용 없는 보고서도 받을 수 있고 빈 양식임을 미리 알린다", async () => {
    open({ [FILE]: () => hwpx("original") }, { ...DOC, content: { report_phase: "interim" } });
    expect(await screen.findByText("적힌 내용이 없어 빈 양식으로 내려받습니다.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: NAME }));
    await waitFor(() => expect(downloadBlob).toHaveBeenCalledTimes(1));
  });

  it("서식 없이 붙인 옛 보고서는 단추 대신 까닭을 보인다", async () => {
    open({}, { ...DOC, form_id: null });
    const list = await row();
    expect(await within(list).findByText(/서식 없이 붙인 보고서라 한글 파일로 내려받을 수 없습니다/)).toBeInTheDocument();
    expect(within(list).queryByRole("button", { name: /내려받기/ })).toBeNull();
    expect(within(list).getByRole("button", { name: /내용 넣기·고치기/ })).toBeInTheDocument();
  });

  it.each([
    ["받은 안내", () => hwpx("original"), /내려받았습니다/],
    ["실패 문구", () => problem(409, "지어낸 실패 문구입니다."), /지어낸 실패 문구/],
  ])("중간·완료를 바꿔 새 버전이 되면 앞서 보인 %s를 지운다", async (_name, answer, shown) => {
    let doc: unknown = DOC;
    mockFetch({
      [FILE]: answer,
      [`/v1/docs/${RID}`]: (init?: RequestInit) => {
        if (init?.method === "PUT") doc = { ...DOC, version: 4, content: { ...DOC.content, report_phase: "interim" } };
        return { doc, saved: true };
      },
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    await userEvent.click(await screen.findByRole("button", { name: NAME }));
    expect(await screen.findByText(shown)).toBeInTheDocument();
    await userEvent.click(within(await row()).getByRole("radio", { name: "중간 보고서" }));
    await waitFor(() => expect(screen.queryByText(shown)).toBeNull());
  });
});
