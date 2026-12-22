/** 과제 폴더 패널 "보고서" — 붙일 때 중간/완료를 반드시 고르고, 붙인 보고서의 값을 바꾼다. 자료는 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import table from "../../../../tests/fixtures/promo/report_content_fields.json";
import { countsLine, hasAnyValue, hasContent, REPORT_CONTENT_KEYS, uploadChecks, uploadMarks, type UploadView } from "./api";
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
  it("보고서 기능 스위치(reports)를 따르고 패널 하나", () => {
    expect(feature.enabledKey).toBe("reports");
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

/* ── 한글 파일 올리기 (ADR 0110) ── */
const NEW = "d-ffffffffffff";
const UPLOAD: UploadView = {
  read: [{ key: "goal", title: "2. 연구목표" }],
  not_read: [{ key: "field", title: "분야", reason: "표시를 찾지 못해 비웠습니다" }],
  too_long: [{ key: "results", title: "5. 연구개발 결과", reason: "5,000자를 넘어 비웠습니다. 줄여서 붙여 넣어 주십시오" }],
  check: [{ key: "goal", title: "2. 연구목표", reason: "다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다" }],
  counts: { read: 1, not_read: 1, too_long: 1, check: 1 },
  phase_notice: "파일에는 완료 보고서로 표시돼 있습니다. 고른 대로 중간 보고서로 두었습니다.",
  guide_notice: "양식 안내 글이 값에 섞였을 수 있습니다 — 확인해 주십시오",
  truncated: false,
};
const UP_DOC = {
  id: NEW,
  version: 1,
  title: "중간 보고서 — 지어낸 과제",
  content: { report_phase: "interim", values: { goal: ["지어낸 목표."], results: [] } },
  meta: { report_upload: { read: ["goal"] } },
};
const FORMS = {
  forms: [
    {
      id: "bylaw_annex06",
      sections: [
        { key: "field", title: "분야", kind: "choice", group: "Ⅰ" },
        { key: "goal", title: "2. 연구목표", kind: "paragraphs", group: "Ⅱ" },
        { key: "results", title: "5. 연구개발 결과", kind: "paragraphs", group: "Ⅱ" },
      ],
    },
  ],
};
const hwpx = (name = "지어낸_보고서.hwpx") => new File([new Uint8Array([80, 75, 3, 4, 1, 2, 3])], name, { type: "application/octet-stream" });
const posts = (calls: { url: string; init?: RequestInit }[]) => calls.filter((c) => c.init?.method === "POST");

describe("한글 파일 올리기 — 도우미", () => {
  it("건수 한 줄·칸별 까닭·적힌 값 판정", () => {
    expect(countsLine(UPLOAD.counts)).toBe("읽은 칸 1개 · 못 읽은 칸 1개 · 길어서 비운 칸 1개 · 확인할 칸 1개");
    expect(countsLine({ read: 2, not_read: 0, too_long: 0 })).toBe("읽은 칸 2개 · 못 읽은 칸 0개 · 길어서 비운 칸 0개"); // 확인할 칸이 없으면 적지 않는다
    expect(uploadChecks(UPLOAD)).toEqual({ goal: "다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다" });
    expect(uploadChecks({ ...UPLOAD, check: undefined })).toEqual({}); // 옛 응답
    expect(uploadMarks(UPLOAD)).toEqual({ field: "표시를 찾지 못해 비웠습니다", results: "5,000자를 넘어 비웠습니다. 줄여서 붙여 넣어 주십시오" });
    expect(uploadMarks(null)).toEqual({});
    expect(hasAnyValue({ values: { lead: "", goal: [], field: ["technology"] } })).toBe(true); // 선택 칸만 있어도 적힌 값
    expect(hasAnyValue({ values: { lead: " ", goal: [] } })).toBe(false);
    expect(hasAnyValue({ report_phase: "final" })).toBe(false);
  });
});

describe("한글 파일 올리기", () => {
  it("종류와 파일을 골라야 보내고, 파일을 몸통으로 한 번 보낸 뒤 읽은 결과와 내용 화면으로 이어진다 (axe 0)", async () => {
    const f = mockFetch({
      "/v1/reports/files": { doc: UP_DOC, upload: UPLOAD, saved: true },
      [`/v1/reports/${NEW}/upload`]: { upload: UPLOAD },
      [`/v1/docs/${NEW}`]: { doc: UP_DOC },
      "/v1/forms": FORMS,
    });
    const view = renderWithProviders(<ReportPanel project={{ id: PID, documents: [] }} />);
    const form = screen.getByRole("form", { name: "한글 파일 올리기" });
    const send = within(form).getByRole("button", { name: "한글 파일 올리기" });
    await userEvent.click(send);
    expect(within(form).getByRole("alert")).toHaveTextContent("중간 보고서인지 완료 보고서인지 고르십시오.");
    // 파일을 골라도 종류를 고르지 않으면 보내지 않는다
    const file = hwpx();
    await userEvent.upload(within(form).getByLabelText("보고서 한글 파일 (HWPX)"), file);
    await userEvent.click(send);
    expect(within(form).getByRole("alert")).toHaveTextContent("중간 보고서인지 완료 보고서인지 고르십시오.");
    expect(posts(f.calls)).toHaveLength(0);

    await userEvent.click(within(form).getByRole("radio", { name: "중간 보고서" }));
    await userEvent.click(send);
    await waitFor(() => expect(posts(f.calls)).toHaveLength(1));
    const post = posts(f.calls)[0]!;
    expect(post.url).toBe(`/v1/reports/files?project_id=${PID}&phase=interim`);
    expect(post.init?.body).toBe(file); // 파일 그대로 — JSON 으로 바꾸지 않는다
    expect((post.init?.headers as Record<string, string>)["content-type"]).toBe("application/octet-stream");

    // 과제 폴더가 목록을 다시 불러 새 보고서가 붙는다 — 그 줄에 읽은 결과가 펼쳐지고 내용 화면이 열린다
    view.rerender(<ReportPanel project={{ id: PID, documents: [{ doc_id: NEW, kind: "report" }] }} />);
    const result = await screen.findByTestId("report-upload-result");
    expect(result).toHaveTextContent("읽은 칸 1개 · 못 읽은 칸 1개 · 길어서 비운 칸 1개 · 확인할 칸 1개");
    expect(result).toHaveTextContent("양식 안내 글이 값에 섞였을 수 있습니다 — 확인해 주십시오");
    expect(result).toHaveTextContent("2. 연구목표 — 다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다");
    expect(result).toHaveTextContent("파일에는 완료 보고서로 표시돼 있습니다.");
    expect(result).toHaveTextContent("분야 — 표시를 찾지 못해 비웠습니다");
    expect(result).toHaveTextContent("5. 연구개발 결과 — 5,000자를 넘어 비웠습니다");
    const editor = await screen.findByRole("group", { name: "중간 보고서 — 지어낸 과제 내용" });
    expect(within(editor).getByLabelText("2. 연구목표")).toHaveValue("지어낸 목표.");
    expect(within(editor).getByLabelText("5. 연구개발 결과")).toHaveAccessibleDescription(/올린 파일: 5,000자를 넘어 비웠습니다/);
    // 확인할 칸은 값이 들어 있어도 칸 아래에 까닭을 보인다
    expect(within(editor).getByLabelText("2. 연구목표")).toHaveAccessibleDescription(/올린 파일: 다음 항목의 머리글을 찾지 못해/);
    expect(posts(f.calls)).toHaveLength(1);
    await expectNoA11yViolations(view.container);
    // 확인할 칸을 고치기 시작하면 알림을 숨기고, 저장하면 읽은 결과를 다시 묻는다(고친 칸은 서버가 뺀다)
    await userEvent.type(within(editor).getByLabelText("2. 연구목표"), " 고쳤다.");
    expect(within(editor).getByLabelText("2. 연구목표")).not.toHaveAccessibleDescription();
    await userEvent.click(within(result).getByRole("button", { name: "칸별 결과 접기" }));
    expect(result).not.toHaveTextContent("분야 — 표시를 찾지 못해 비웠습니다");
    const asked = () => f.calls.filter((c) => c.url === `/v1/reports/${NEW}/upload`).length;
    const before = asked();
    await userEvent.click(within(editor).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(asked()).toBe(before + 1)); // 저장 뒤 한 번 다시 묻는다
  });

  it("서버가 받지 않으면 그 문구를 보이고, 너무 큰 파일은 보내지 않는다", async () => {
    const f = mockFetch({
      "/v1/reports/files": () => problem(422, "연구완료(중간) 보고서 서식이 아닙니다. 세칙 별지 제6호서식의 한글 파일인지 확인해 주십시오."),
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [] }} />);
    const form = screen.getByRole("form", { name: "한글 파일 올리기" });
    await userEvent.click(within(form).getByRole("radio", { name: "완료 보고서" }));
    const input = within(form).getByLabelText("보고서 한글 파일 (HWPX)");
    await userEvent.click(within(form).getByRole("button", { name: "한글 파일 올리기" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("올릴 한글 파일을 고르십시오.");
    const big = hwpx("큰_파일.hwpx");
    Object.defineProperty(big, "size", { value: 20 * 1024 * 1024 + 1 });
    await userEvent.upload(input, big);
    await userEvent.click(within(form).getByRole("button", { name: "한글 파일 올리기" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("파일이 너무 큽니다. 20MB까지 올릴 수 있습니다.");
    expect(posts(f.calls)).toHaveLength(0);
    await userEvent.upload(input, hwpx());
    await userEvent.click(within(form).getByRole("button", { name: "한글 파일 올리기" }));
    expect(await within(form).findByText(/연구완료\(중간\) 보고서 서식이 아닙니다/)).toBeInTheDocument();
    expect(posts(f.calls)).toHaveLength(1);
    expect(posts(f.calls)[0]!.url).toBe(`/v1/reports/files?project_id=${PID}&phase=final`);
  });

  it("올리는 동안 표시와 [취소] — 취소하면 기다리지 않고, 서버가 늦게 만든 문서도 보이게 목록을 두 번 더 다시 부른다", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { qc } = (() => {
        mockFetch({ "/v1/reports/files": () => new Promise(() => undefined) });
        return renderWithProviders(<ReportPanel project={{ id: PID, documents: [] }} />);
      })();
      const refetched = vi.spyOn(qc, "invalidateQueries");
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      const form = screen.getByRole("form", { name: "한글 파일 올리기" });
      await user.click(within(form).getByRole("radio", { name: "중간 보고서" }));
      await user.upload(within(form).getByLabelText("보고서 한글 파일 (HWPX)"), hwpx());
      await user.click(within(form).getByRole("button", { name: "한글 파일 올리기" }));
      expect(await within(form).findByText("파일을 읽는 중…")).toBeInTheDocument();
      expect(within(form).queryByRole("button", { name: "한글 파일 올리기" })).toBeNull();
      await user.click(within(form).getByRole("button", { name: "취소" }));
      expect(within(form).getByText("올리기를 취소했습니다. 이미 올라갔으면 잠시 뒤 목록에 보입니다.")).toBeInTheDocument();
      expect(within(form).getByRole("button", { name: "한글 파일 올리기" })).toBeEnabled();
      expect(refetched).toHaveBeenCalledTimes(1); // 바로 한 번
      await vi.advanceTimersByTimeAsync(3000);
      expect(refetched).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(5000);
      expect(refetched).toHaveBeenCalledTimes(3); // 3초·8초 뒤 한 번씩 더
      await vi.advanceTimersByTimeAsync(20000);
      expect(refetched).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("다시 올리기 — 적힌 내용이 있으면 바꾸기 전에 확인을 받고, 지금 버전을 함께 보낸다", async () => {
    const after = { ...DOC, version: 2, content: { values: { goal: ["파일의 목표."] }, report_phase: "final" }, meta: { report_upload: {} } };
    const f = mockFetch({
      [`/v1/reports/${RID}/files`]: { doc: after, upload: { ...UPLOAD, phase_notice: null }, saved: true },
      [`/v1/reports/${RID}/upload`]: { upload: { ...UPLOAD, phase_notice: null } },
      [`/v1/docs/${RID}`]: { doc: DOC },
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    await userEvent.click(await screen.findByRole("button", { name: /한글 파일 다시 올리기/ }));
    const form = screen.getByRole("form", { name: /한글 파일 다시 올리기/ });
    const file = hwpx();
    await userEvent.upload(within(form).getByLabelText("보고서 한글 파일 (HWPX)"), file);
    await userEvent.click(within(form).getByRole("button", { name: "올리기" }));
    const ask = within(form).getByRole("alertdialog", { name: "덮어쓰기 확인" });
    expect(ask).toHaveTextContent("지금 적힌 내용이 올린 파일의 내용으로 모두 바뀝니다.");
    expect(posts(f.calls)).toHaveLength(0);
    await userEvent.click(within(ask).getByRole("button", { name: "그대로 두기" }));
    expect(within(form).queryByRole("alertdialog")).toBeNull();
    expect(posts(f.calls)).toHaveLength(0);
    await userEvent.click(within(form).getByRole("button", { name: "올리기" }));
    await userEvent.click(within(form).getByRole("button", { name: "파일 내용으로 바꾸기" }));
    await waitFor(() => expect(posts(f.calls)).toHaveLength(1));
    expect(posts(f.calls)[0]!.url).toBe(`/v1/reports/${RID}/files?base_version=1`);
    expect(posts(f.calls)[0]!.init?.body).toBe(file);
    expect(await screen.findByTestId("report-upload-result")).toHaveTextContent("읽은 칸 1개");
  });

  it("다시 올리기 — 빈 보고서는 확인 없이 바로 보낸다", async () => {
    const blank = { id: RID, version: 3, title: "중간 보고서", content: { report_phase: "interim" } };
    const f = mockFetch({
      [`/v1/reports/${RID}/files`]: { doc: { ...blank, version: 4 }, upload: UPLOAD, saved: true },
      [`/v1/docs/${RID}`]: { doc: blank },
    });
    renderWithProviders(<ReportPanel project={{ id: PID, documents: [{ doc_id: RID, kind: "report" }] }} />);
    await userEvent.click(await screen.findByRole("button", { name: /한글 파일 다시 올리기/ }));
    const form = screen.getByRole("form", { name: /한글 파일 다시 올리기/ });
    await userEvent.upload(within(form).getByLabelText("보고서 한글 파일 (HWPX)"), hwpx());
    await userEvent.click(within(form).getByRole("button", { name: "올리기" }));
    await waitFor(() => expect(posts(f.calls)).toHaveLength(1));
    expect(posts(f.calls)[0]!.url).toBe(`/v1/reports/${RID}/files?base_version=3`);
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });
});

