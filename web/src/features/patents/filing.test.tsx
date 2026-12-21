/** [특허 출원 완료] 표시 패널 (E1) — 순수 규칙(날짜·한 줄 요약), 과제 폴더 패널 등록(모든 과제), 켜기(확인 창 → PUT {filed:true}),
 *  취소하면 보내지 않음, 끄기(바로 PUT {filed:false}), 읽지 못함 안내, 접근성. 자료는 모두 지어낸 것이다. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { buildRegistry, projectPanelsFor } from "@/app/registry";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature } from "./feature";
import FilingPanel from "./FilingPanel";
import { FILING_CONFIRM, filedOnLabel, filingSummary } from "./filing";

const PID = "p-aaaaaaaaaaaa";
const URL = `/v1/patents/projects/${PID}/filing`;
const OFF = { has_patent_docs: true, filed: false, filed_on: null };
const ON = { has_patent_docs: true, filed: true, filed_on: "2026-12-21" };

afterEach(() => vi.unstubAllGlobals());

describe("규칙", () => {
  it("날짜는 시간대와 무관하게 글자로", () => {
    expect(filedOnLabel("2026-01-05")).toBe("2026. 1. 5.");
    expect(filedOnLabel(null)).toBe("");
    expect(filedOnLabel("2026-1-5")).toBe("");
  });
  it("한 줄 요약", () => {
    expect(filingSummary(OFF)).toBe("출원 완료 표시 없음");
    expect(filingSummary(ON)).toBe("출원 완료로 표시함 · 2026. 12. 21.");
  });
  it("과제 폴더 패널은 특허 문서가 없는 과제에도 보인다", () => {
    const reg = buildRegistry([feature]);
    const ids = (documents: { doc_id: string; kind: string }[]) =>
      projectPanelsFor(reg, { id: PID, documents }, { role: "guest", features: { patents: true } }).map((p) => p.id);
    expect(ids([])).toEqual(["patent-filing"]);
    expect(ids([{ doc_id: "d-aaaaaaaaaaa1", kind: "prior_art" }])).toEqual(["patent-filing"]);
    expect(projectPanelsFor(reg, { id: PID }, { role: "staff", features: { patents: false } })).toEqual([]);
  });
});

describe("패널", () => {
  it("켜기는 확인 창을 거치고, 취소하면 보내지 않는다", async () => {
    const user = userEvent.setup();
    let state: Record<string, unknown> = OFF;
    const { calls } = mockFetch({
      [URL]: (init?: RequestInit) => {
        if (init?.method === "PUT") state = JSON.parse(String(init.body)).filed ? ON : OFF;
        return state;
      },
    });
    const { container } = renderWithProviders(<FilingPanel project={{ id: PID }} />);
    expect(await screen.findByTestId("patent-filing-state")).toHaveTextContent("출원 완료 표시 없음");
    expect(screen.getByText(/출원 전 기술 세부 내용 공개 주의/)).toBeInTheDocument();
    await expectNoA11yViolations(container);

    await user.click(screen.getByRole("button", { name: "특허 출원 완료로 표시" }));
    const dialog = await screen.findByRole("dialog", { name: "특허 출원 완료로 표시할까요?" });
    expect(dialog).toHaveTextContent(FILING_CONFIRM);
    await user.click(within(dialog).getByRole("button", { name: "취소" }));
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "특허 출원 완료로 표시" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "표시하기" }));
    expect(await screen.findByText("출원 완료로 표시함 · 2026. 12. 21.")).toBeInTheDocument();
    const puts = calls.filter((c) => c.init?.method === "PUT");
    expect(puts).toHaveLength(1);
    expect(JSON.parse(String(puts[0]!.init!.body))).toEqual({ filed: true }); // 다른 값은 보내지 않는다
    expect(screen.queryByText(/출원 전 기술 세부 내용 공개 주의/)).not.toBeInTheDocument();
    expect(screen.getByText(/출원 이후 추가된 개선 내용은 공개 전 확인/)).toBeInTheDocument();

    // 끄기는 바로
    await user.click(screen.getByRole("button", { name: "출원 완료 표시 끄기" }));
    expect(await screen.findByText("출원 완료 표시 없음")).toBeInTheDocument();
    expect(JSON.parse(String(calls.filter((c) => c.init?.method === "PUT")[1]!.init!.body))).toEqual({ filed: false });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("읽지 못하면 안내만 — 단추가 없다", async () => {
    mockFetch({ [URL]: () => problem(409, "특허 출원 완료 표시를 읽지 못했습니다. 관리자에게 알려 주십시오.") });
    renderWithProviders(<FilingPanel project={{ id: PID }} />);
    expect(await screen.findByText(/표시를 읽지 못했습니다/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "특허 출원 완료로 표시" })).not.toBeInTheDocument();
  });
});
