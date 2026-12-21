/** 과제 폴더 패널 "보고서" — 붙일 때 중간/완료를 반드시 고르고, 붙인 보고서의 값을 바꾼다. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import table from "../../../../tests/fixtures/promo/report_content_fields.json";
import { hasContent, REPORT_CONTENT_KEYS } from "./api";
import { feature } from "./feature";
import ReportPanel from "./ReportPanel";

const PID = "p-aaaaaaaaaaaa";
const RID = "d-dddddddddddd";
const DOC = { id: RID, version: 1, title: "연구완료 (중간) 보고서", content: { values: { goal: ["지어낸 목표"] } } };

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("내용 있음 판정 — 서버와 같은 칸", () => {
  it("칸 목록이 서버 시험 표와 같다", () => {
    expect(REPORT_CONTENT_KEYS).toEqual(table.keys);
  });
  it("홍보문이 쓰지 않는 칸(책임자 등)만 있으면 내용 없음", () => {
    expect(hasContent({ values: { lead: "지어낸 이름", members: "지어낸 이름" } })).toBe(false);
    expect(hasContent({ values: { results: ["", "지어낸 결과"] } })).toBe(true);
    expect(hasContent({ values: { period: "2027.1 ~ 2027.12" } })).toBe(true);
    expect(hasContent(undefined)).toBe(false);
  });
});

describe("보고서 패널", () => {
  it("과제 폴더 스위치를 따르고 패널 하나", () => {
    expect(feature.enabledKey).toBe("projects");
    expect(feature.projectPanels?.map((p) => p.id)).toEqual(["reports"]);
  });

  it("붙일 때 종류를 고르지 않으면 안내, 고르면 한 번 보낸다 / 붙인 보고서의 값을 바꾸면 내용 그대로 보낸다 (axe 0)", async () => {
    const { calls, container } = (() => {
      const f = mockFetch({
        [`/v1/docs/${RID}`]: (init?: RequestInit) =>
          init?.method === "PUT" ? { doc: { ...DOC, version: 2, content: { ...DOC.content, report_phase: "final" } }, saved: true } : { doc: DOC },
        [`/v1/projects/${PID}/docs`]: (init?: RequestInit) => ({ doc: { id: "d-eeeeeeeeeeee", version: 1, title: "중간 보고서", content: JSON.parse(String(init?.body)).content } }),
      });
      return { ...f, ...renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />) };
    })();
    const list = await screen.findByRole("list", { name: "붙인 보고서" });
    expect(await within(list).findByText("아직 고르지 않음")).toBeInTheDocument();
    await expectNoA11yViolations(container);
    await userEvent.click(within(list).getByRole("radio", { name: "완료 보고서" }));
    await waitFor(() => expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(1));
    const put = calls.find((c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ base_version: 1, content: { values: { goal: ["지어낸 목표"] }, report_phase: "final" } });

    const form = screen.getByRole("form", { name: "보고서 붙이기" });
    await userEvent.click(within(form).getByRole("button", { name: "보고서 붙이기" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("중간 보고서인지 완료 보고서인지 고르십시오.");
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
    await userEvent.click(within(form).getByRole("radio", { name: "중간 보고서" }));
    await userEvent.click(within(form).getByRole("button", { name: "보고서 붙이기" }));
    await waitFor(() => expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(1));
    const post = calls.find((c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ kind: "report", form_id: "bylaw_annex06", title: "중간 보고서", content: { report_phase: "interim" } });
  });

  it("내용이 없으면 알리고, 칸별 글을 붙여 [저장]에서 한 번 보낸다(고른 값은 그대로)", async () => {
    const blank = { id: RID, version: 1, title: "중간 보고서", content: { report_phase: "interim" } };
    const f = mockFetch({
      [`/v1/docs/${RID}`]: (init?: RequestInit) => (init?.method === "PUT" ? { doc: { ...blank, version: 2 }, saved: true } : { doc: blank }),
      "/v1/forms": {
        forms: [
          {
            id: "bylaw_annex06",
            sections: [
              { key: "goal", title: "2. 연구목표", kind: "paragraphs", group: "Ⅱ" },
              { key: "period", title: "연구기간", kind: "text", group: "Ⅰ" },
              { key: "field", title: "분야", kind: "choice", group: "Ⅰ" },
            ],
          },
        ],
      },
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    expect(await screen.findByTestId("report-empty")).toHaveTextContent("내용이 없어 홍보문 자료로 쓰이지 않습니다");
    await userEvent.click(screen.getByRole("button", { name: /내용 넣기·고치기/ }));
    const editor = await screen.findByRole("group", { name: "중간 보고서 내용" });
    expect(within(editor).queryByLabelText("분야")).toBeNull(); // 글 칸만
    await userEvent.type(within(editor).getByLabelText("2. 연구목표"), "배수로 막힘을 영상으로 판독한다.{enter}시험 구간을 정한다.");
    await userEvent.type(within(editor).getByLabelText("연구기간"), "2027.1 ~ 2027.12");
    expect(f.calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);
    await userEvent.click(within(editor).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(f.calls.filter((c) => c.init?.method === "PUT")).toHaveLength(1));
    const put = f.calls.find((c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({
      base_version: 1,
      content: { report_phase: "interim", values: { goal: ["배수로 막힘을 영상으로 판독한다.", "시험 구간을 정한다."], period: "2027.1 ~ 2027.12" } },
    });
  });
});
