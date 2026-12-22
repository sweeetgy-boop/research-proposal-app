/** 잠긴 보고서(ADR 0108) — 보고서 패널에 "잠김" 줄로만 보인다. 중간·완료 고르기·다시 올리기·내용 고치기가 없고
 *  그 문서를 읽으러 가지도 않는다. 자료는 지어낸 것이다. */
import { screen, within } from "@testing-library/react";
import { clearSession, setSession } from "@/auth/session";
import { mockFetch, renderWithProviders } from "@/test/utils";
import ReportPanel from "./ReportPanel";

const PID = "p-aaaaaaaaaaaa";
const OPEN_ID = "d-dddddddddddd";
const LOCKED_ID = "d-eeeeeeeeeeee";
const OFF = "이 문서를 다루는 기능이 꺼져 있어 지금은 열 수 없습니다. 관리자에게 알려 주십시오.";
const OPEN_DOC = { id: OPEN_ID, version: 1, title: "열리는 중간 보고서", content: { values: { goal: ["지어낸 목표"] }, report_phase: "interim" } };

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("잠긴 보고서", () => {
  it("잠김 줄로만 보이고 고르기·올리기·고치기가 없다 — 열리는 보고서는 그대로", async () => {
    const { calls } = mockFetch({ [`/v1/docs/${OPEN_ID}`]: { doc: OPEN_DOC } });
    renderWithProviders(
      <ReportPanel
        project={{
          id: PID,
          documents: [
            { doc_id: OPEN_ID, kind: "report" },
            { doc_id: LOCKED_ID, kind: "report", title: "잠긴 보고서", locked: true, lock_message: OFF },
          ],
        }}
      />,
    );
    const list = await screen.findByRole("list", { name: "붙인 보고서" });
    expect(await within(list).findByText("열리는 중간 보고서")).toBeInTheDocument();
    const rows = within(list).getAllByRole("listitem");
    const locked = rows.find((li) => li.getAttribute("data-locked") === "true")!;
    expect(rows.filter((li) => li.getAttribute("data-locked") === "true")).toHaveLength(1);
    expect(within(locked).getByText("잠긴 보고서")).toBeInTheDocument();
    expect(within(locked).getByText("잠김")).toBeInTheDocument();
    expect(within(locked).getByText(OFF)).toBeInTheDocument(); // 서버가 준 문구 그대로
    expect(within(locked).queryByRole("radio")).toBeNull();
    expect(within(locked).queryByRole("button")).toBeNull();
    expect(within(locked).queryByRole("link")).toBeNull();
    // 열리는 보고서 줄에는 고르기가 그대로 있다
    const open = rows.find((li) => li.getAttribute("data-locked") !== "true")!;
    expect(within(open).getAllByRole("radio").length).toBeGreaterThan(0);
    // 잠긴 문서는 읽으러 가지 않는다(가면 409 다)
    expect(calls.some((c) => c.url.includes(LOCKED_ID))).toBe(false);
  });
});
