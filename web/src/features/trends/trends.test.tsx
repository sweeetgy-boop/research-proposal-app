/** 연구동향보고서 화면 (ADR 0100) — 순수 규칙, 메뉴 등록, 새 보고서(한 자씩 쳐도 보내지 않음 → 단추로만),
 *  보고서 화면(구획 6개·문장 끝 출처 번호·출처 목록·맨 위 안내), 고친 문장의 출처 검사, AI 실패 화면. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, menuView } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "@/features/projects/feature";
import type { TrendReport, TrendSection } from "./api";
import { feature } from "./feature";
import { citeMarks, editProblem, foundLine, fromDraft, inputProblem, parseKeywords, parseSourceNumbers, showMaterials } from "./model";

const ID = "d-aaaaaaaaaaaa";
const section = (key: TrendSection["key"], title: string, part: string, extra: Partial<TrendSection> = {}): TrendSection => ({
  key,
  title,
  part,
  status: "ok",
  status_label: null,
  found: 1,
  sentences: [],
  materials: [],
  ...extra,
});
const REPORT: TrendReport = {
  doc_id: ID,
  version: 1,
  title: "연구동향보고서 — 선로 배수 감지",
  topic: "선로 배수 감지",
  keywords: ["배수"],
  project_id: null,
  updated_at: "2026-12-20T00:30:00+00:00",
  shared: false,
  editable: true,
  edited: false,
  notice: "요청한 시점(2026-12-20 09:30)에 찾은 자료로 만든 초안입니다.",
  searched_at: "2026-12-20 09:30",
  search: {
    queries: ["선로 배수 감지", "배수"],
    found: [
      { label: "ScienceON", count: 1 },
      { label: "OpenAlex 논문", count: 1 },
    ],
    live_label: "실시간 검색을 함께 했습니다.",
    live: [],
  },
  dropped: 2,
  dropped_notice: "근거를 확인하지 못해 뺀 문장 2개",
  ai: { ok: true, called: true, notice: null },
  parts: [
    { key: "summary", title: "1. 요약", sections: ["summary"] },
    { key: "research", title: "2. 국내외 연구 동향", sections: ["domestic", "foreign"] },
    { key: "patents", title: "3. 주요 특허", sections: ["patents"] },
    { key: "own", title: "4. 사내 관련 과제", sections: ["own"] },
    { key: "implications", title: "5. 시사점", sections: ["implications"] },
    { key: "sources", title: "6. 출처 목록", sections: [] },
  ],
  sections: [
    section("summary", "요약", "summary", { found: 0, sentences: [{ text: "국내외 연구가 확인된다.", sources: [1, 2] }] }),
    section("domestic", "국내 연구", "research", { sentences: [{ text: "배수 막힘을 영상으로 감지한다.", sources: [1] }] }),
    section("foreign", "국외 연구", "research", { sentences: [{ text: "센서로 배수를 감시한다.", sources: [2] }] }),
    section("patents", "주요 특허", "patents", { found: 0, status: "no_material", status_label: "확인된 자료 없음" }),
    section("own", "사내 관련 과제", "own", { found: 0, status: "no_material", status_label: "확인된 자료 없음" }),
    section("implications", "시사점", "implications", { found: 0, status: "no_grounded", status_label: "근거가 확인된 내용이 없습니다" }),
  ],
  sources: [
    { n: 1, title: "배수 감지 국내 논문", by: "가상대학교", year: 2024, source_label: "ScienceON", url: "https://example.org/a", category_label: "국내 연구" },
    { n: 2, title: "Drainage monitoring", by: "", year: null, source_label: "OpenAlex 논문", url: null, category_label: "국외 연구" },
  ],
};

const REG = buildRegistry([projectsFeature, feature]);
function App() {
  return (
    <RegistryProvider registry={REG}>
      <Routes>
        {featureRoutes(REG.routes)}
        <Route path="*" element={<p>다른 화면</p>} />
      </Routes>
    </RegistryProvider>
  );
}
type Routes_ = Parameters<typeof mockFetch>[0];
function open(route: string, routes: Routes_ = {}) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features: { projects: true, trends: true } },
    "/v1/trends": { reports: [] },
    [`/v1/trends/${ID}`]: { report: REPORT },
    ...routes,
  });
  return { ...fetched, ...renderWithProviders(<App />, { route }) };
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("순수 규칙", () => {
  it("키워드·입력 검사·출처 번호", () => {
    expect(parseKeywords(" 배수, drainage ,, 배수\n감지 ")).toEqual(["배수", "drainage", "감지"]);
    expect(inputProblem("  ", [])).toMatch("주제를");
    expect(inputProblem("가".repeat(81), [])).toMatch("80자");
    expect(inputProblem("주제", ["a", "b", "c", "d", "e", "f"])).toMatch("5개");
    expect(inputProblem("주제", ["가".repeat(41)])).toMatch("40자");
    expect(inputProblem("주제", ["배수"])).toBeNull();
    expect(citeMarks([1, 3])).toBe("[1][3]");
    expect(parseSourceNumbers("3, 1 [1] x 0")).toEqual([1, 3]);
    expect(foundLine(REPORT)).toBe("ScienceON 1건 · OpenAlex 논문 1건");
    expect(showMaterials({ ai: { ok: false, called: true, notice: null } }, { status: "ai_failed" })).toBe(true);
    expect(showMaterials({ ai: { ok: true, called: true, notice: null } }, { status: "ai_failed" })).toBe(false);
    expect(showMaterials({ ai: { ok: false, called: true, notice: null } }, { status: "no_grounded" })).toBe(false);
  });

  it("AI 가 성공한 보고서에 자료 목록이 실려 와도 그리지 않는다", async () => {
    const odd: TrendReport = {
      ...REPORT,
      sections: REPORT.sections.map((s) => (s.key === "patents" ? { ...s, materials: [REPORT.sources[0]!] } : s)),
    };
    open(`/trends/${ID}`, { [`/v1/trends/${ID}`]: { report: odd } });
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 감지" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "찾은 자료" })).toBeNull();
  });

  it("고친 문장에도 출처가 있어야 한다", () => {
    expect(editProblem([{ text: "문장", sourcesText: "" }], [1, 2])).toMatch("출처 번호가 없는 문장");
    expect(editProblem([{ text: "문장", sourcesText: "9" }], [1, 2])).toMatch("없는 번호가 있습니다: 9");
    expect(editProblem([{ text: "  ", sourcesText: "" }], [1])).toBeNull(); // 빈 글 = 뺀 문장
    expect(editProblem([{ text: "문장", sourcesText: "2, 1" }], [1, 2])).toBeNull();
    expect(fromDraft([{ text: " 문장 ", sourcesText: "2, 1" }, { text: "", sourcesText: "" }])).toEqual([{ text: "문장", sources: [1, 2] }]);
  });
});

describe("메뉴 등록", () => {
  it("연구정보실 묶음의 연구동향보고서 — 로그인한 누구나, 과제 폴더 동작·문서 종류", () => {
    for (const role of ["guest", "staff", "admin"]) {
      const view = menuView(REG, { role });
      const info = view.groups.find((g) => g.label === "연구정보실");
      expect(info?.items.map((i) => i.label)).toEqual(["연구동향보고서"]);
      expect(info?.items[0]?.to).toBe("/trends");
    }
    expect(menuView(REG, { role: "staff", features: { trends: false } }).groups.some((g) => g.label === "연구정보실")).toBe(false);
    expect(feature.projectActions?.[0]?.to({ id: "p-aaaaaaaaaaaa" })).toBe("/trends?project=p-aaaaaaaaaaaa");
    expect(feature.docKinds?.[0]?.open({ doc_id: ID, kind: "trend_report" })).toBe(`/trends/${ID}`);
    expect(REG.routes.filter((r) => r.featureId === "trends").every((r) => r.auth === "login")).toBe(true);
  });
});

describe("새 보고서 (/trends)", () => {
  it("한 자씩 쳐도 요청하지 않고 [보고서 만들기]에서 한 번 — 보고서 화면으로 간다 (axe 0)", async () => {
    const { calls, container } = open("/trends", {
      "/v1/trends/ai/report": (init?: RequestInit) => (init?.method === "POST" ? { report: REPORT } : problem(405, "")),
    });
    expect(await screen.findByRole("heading", { level: 1, name: "연구동향보고서" })).toBeInTheDocument();
    expect(await screen.findByText("아직 만든 보고서가 없습니다")).toBeInTheDocument();
    const form = screen.getByRole("form", { name: "새 연구동향보고서" });
    await userEvent.type(within(form).getByLabelText("주제"), "선로 배수 감지");
    await userEvent.type(within(form).getByLabelText("키워드 (선택)"), "배수, drainage");
    expect(calls.filter((c) => c.url.includes("/ai/"))).toHaveLength(0); // 치는 동안 보내지 않는다
    await expectNoA11yViolations(container);
    await userEvent.click(within(form).getByRole("button", { name: "보고서 만들기" }));
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 감지" })).toBeInTheDocument();
    const posts = calls.filter((c) => c.url === "/v1/trends/ai/report");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(String(posts[0]?.init?.body))).toEqual({ topic: "선로 배수 감지", keywords: ["배수", "drainage"], project_id: null });
  });

  it("과제 폴더에서 오면 그 과제에 단다, 서버 오류는 배너", async () => {
    const { calls } = open("/trends?project=p-aaaaaaaaaaaa", {
      "/v1/projects/p-aaaaaaaaaaaa": { project: { id: "p-aaaaaaaaaaaa", title: "배수 과제" }, stages: [] },
      "/v1/trends/ai/report": () => problem(422, "주제는 80자까지입니다."),
    });
    expect(await screen.findByText("배수 과제")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("주제"), "배수");
    await userEvent.click(screen.getByRole("button", { name: "보고서 만들기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("주제는 80자까지입니다.");
    const post = calls.find((c) => c.url === "/v1/trends/ai/report");
    expect(JSON.parse(String(post?.init?.body)).project_id).toBe("p-aaaaaaaaaaaa");
  });

  it("내 보고서 목록", async () => {
    open("/trends", {
      "/v1/trends": {
        reports: [{ doc_id: ID, title: REPORT.title, topic: "선로 배수 감지", version: 1, project_id: null, updated_at: REPORT.updated_at, searched_at: "2026-12-20 09:30", sources: 2, ai_ok: true }],
      },
    });
    const list = await screen.findByRole("list", { name: "내 보고서 목록" });
    expect(within(list).getByRole("link", { name: "선로 배수 감지" })).toHaveAttribute("href", `/trends/${ID}`);
    expect(within(list).getByText("출처 2건")).toBeInTheDocument();
  });
});

describe("보고서 화면 (/trends/:id)", () => {
  it("맨 위 안내·구획 6개·문장 끝 출처 번호·출처 목록 (axe 0, 내부 번호 없음)", async () => {
    const { container } = open(`/trends/${ID}`);
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 감지" })).toBeInTheDocument();
    const notice = screen.getByRole("status", { name: "이 보고서의 자료" });
    expect(notice).toHaveTextContent("요청한 시점(2026-12-20 09:30)에 찾은 자료로 만든 초안입니다.");
    expect(notice).toHaveTextContent("자료원별 건수: ScienceON 1건 · OpenAlex 논문 1건");
    expect(notice).toHaveTextContent("근거를 확인하지 못해 뺀 문장 2개");
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual(["1. 요약", "2. 국내외 연구 동향", "3. 주요 특허", "4. 사내 관련 과제", "5. 시사점", "6. 출처 목록"]);
    const domestic = screen.getByTestId("trend-section-domestic");
    expect(domestic).toHaveTextContent("배수 막힘을 영상으로 감지한다.[1]");
    expect(within(domestic).getByRole("link", { name: "[1]" })).toHaveAttribute("href", "#src-1");
    expect(screen.getByTestId("trend-section-patents")).toHaveTextContent("확인된 자료 없음");
    expect(screen.queryByRole("button", { name: "주요 특허 고치기" })).toBeNull(); // 자료가 없는 구획은 고칠 문장도 없다
    expect(screen.getByRole("button", { name: "요약 고치기" })).toBeInTheDocument();
    expect(screen.getByTestId("trend-section-implications")).toHaveTextContent("근거가 확인된 내용이 없습니다");
    const sources = screen.getByRole("list", { name: "출처 목록" });
    const rows = within(sources).getAllByRole("listitem");
    expect(rows.map((r) => r.id)).toEqual(["src-1", "src-2"]);
    expect(rows[0]).toHaveTextContent("[1] 배수 감지 국내 논문 — 가상대학교 · 2024 · ScienceON");
    expect(within(rows[0]!).getByRole("link", { name: /원문/ })).toHaveAttribute("href", "https://example.org/a");
    expect(container.textContent).not.toMatch(/\b(?:scienceon|openalex|own|alio|ntis|kipris_kr):/);
    expect(container.textContent).not.toMatch(/\brun\b/i);
    await expectNoA11yViolations(container);
  });

  it("[고치기] — 출처 번호가 없으면 저장할 수 없고, 있으면 한 번 저장", async () => {
    const saved: TrendReport = {
      ...REPORT,
      version: 2,
      edited: true,
      sections: REPORT.sections.map((s) => (s.key === "domestic" ? { ...s, sentences: [{ text: "고친 국내 문장.", sources: [1] }] } : s)),
    };
    const { calls } = open(`/trends/${ID}`, {
      [`/v1/trends/${ID}`]: (init?: RequestInit) => (init?.method === "PUT" ? { report: saved, saved: true } : { report: REPORT }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "국내 연구 고치기" }));
    const editor = screen.getByRole("group", { name: "국내 연구 고치기" });
    const text = within(editor).getByLabelText("국내 연구 문장 1");
    const nums = within(editor).getByLabelText("국내 연구 문장 1 출처 번호");
    await userEvent.clear(text);
    await userEvent.type(text, "고친 국내 문장.");
    await userEvent.clear(nums);
    expect(within(editor).getByRole("alert")).toHaveTextContent("출처 번호가 없는 문장은 저장할 수 없습니다");
    expect(within(editor).getByRole("button", { name: "저장" })).toBeDisabled();
    await userEvent.type(nums, "1");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0); // 치는 동안 저장하지 않는다
    await userEvent.click(within(editor).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(screen.getByTestId("trend-section-domestic")).toHaveTextContent("고친 국내 문장.[1]"));
    const put = calls.filter((c) => c.init?.method === "PUT");
    expect(put).toHaveLength(1);
    expect(JSON.parse(String(put[0]?.init?.body))).toEqual({
      base_version: 1,
      sections: [{ key: "domestic", sentences: [{ text: "고친 국내 문장.", sources: [1] }] }],
    });
  });

  it("AI 가 실패하면 찾은 자료의 목록과 사유 — 빈 보고서를 성공처럼 보이지 않는다", async () => {
    const failed: TrendReport = {
      ...REPORT,
      dropped: 0,
      dropped_notice: null,
      ai: { ok: false, called: true, notice: "AI 서술을 만들지 못했습니다 (호출 실패). 찾은 자료의 목록만 보입니다 — [다시 만들기]를 눌러 주십시오." },
      sources: [],
      sections: REPORT.sections.map((s) =>
        s.key === "domestic"
          ? { ...s, status: "ai_failed" as const, status_label: "AI 서술을 만들지 못했습니다 — 찾은 자료의 목록만 보입니다", sentences: [], materials: [REPORT.sources[0]!] }
          : { ...s, sentences: [] },
      ),
    };
    open(`/trends/${ID}`, { [`/v1/trends/${ID}`]: { report: failed } });
    expect(await screen.findByRole("alert")).toHaveTextContent("AI 서술을 만들지 못했습니다 (호출 실패)");
    const domestic = screen.getByTestId("trend-section-domestic");
    expect(within(domestic).getByRole("list", { name: "찾은 자료" })).toHaveTextContent("배수 감지 국내 논문");
    expect(screen.getByText("본문에서 인용한 자료가 없습니다.")).toBeInTheDocument();
  });

  it("공유로 연 보고서는 고치기·다시 만들기가 없다, 없는 보고서는 안내", async () => {
    const r = open(`/trends/${ID}`, { [`/v1/trends/${ID}`]: { report: { ...REPORT, shared: true, editable: false } } });
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 감지" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /고치기/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "다시 만들기" })).toBeNull();
    expect(screen.getByRole("button", { name: "한글 파일 내려받기" })).toBeInTheDocument();
    r.unmount();
    open(`/trends/${ID}`, { [`/v1/trends/${ID}`]: () => problem(404, "문서를 찾을 수 없습니다.") });
    expect(await screen.findByRole("alert")).toHaveTextContent("문서를 찾을 수 없습니다.");
  });
});
