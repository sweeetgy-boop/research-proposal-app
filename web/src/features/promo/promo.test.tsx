/** 연구과제 홍보문 화면 (ADR 0106, 덧붙임 — 시작·중간·종료) — 순수 규칙, 메뉴 등록, 고르기(한 자씩 쳐도 찾지 않음 → [찾기], 갈래 고르기 → [초안 만들기] 한 번),
 *  초안 화면(맨 위 안내·근거 출처·갈래별 탭·영상 대본 표·문의처 빈칸), 고치기(치는 동안 저장 안 함), 새 수치 거절 안내.
 *  자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, menuView } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "@/features/projects/feature";
import type { DisclosureAlio, DisclosureBulk, DisclosureFill, DisclosureList, DisclosureRow, Promo, PromoSourceRow, StageOptions } from "./api";
import { alioCheckLine, alioLine, filterRows, pickedTitles, recount, withRow } from "./disclosure";
import DisclosureTab from "./DisclosureTab";
import { feature } from "./feature";
import { askedSources, downloadBlocked, draftProblem, initialStage, kindHasText, lengthProblem, linesOf, pressEdit, projectDraftProblem, sourceMeta, videoEdit } from "./model";

const ID = "d-aaaaaaaaaaaa";
const ROW: PromoSourceRow = {
  title: "선로 배수 영상 판독 연구",
  year: 2024,
  department: "가상연구처",
  pi: "가상연구처",
  project_type: "",
  ref: { doc_id: "alio:own-zzzz", title: "선로 배수 영상 판독 연구", source: "alio", source_label: "알리오 공시", url: null },
};
const PROMO: Promo = {
  doc_id: ID,
  version: 1,
  title: "성과 홍보문 — 선로 배수 영상 판독 연구",
  project_id: null,
  updated_at: "2026-12-20T00:30:00+00:00",
  shared: false,
  editable: true,
  edited: false,
  stage: "final",
  stage_label: "종료",
  stage_line: "홍보 단계: 종료",
  basis: "summary",
  notice: "초안 — 홍보 담당 확인 전 배포하지 마십시오",
  caution: { patent: "none", on: false, title: null, text: null, filed_notice: null, method_warning: null },
  confirm: { needed: false, confirmed: true, label: null },
  source: { title: "선로 배수 영상 판독 연구", year: 2024, department: "가상연구처", line: "근거: 「선로 배수 영상 판독 연구」 공시 요약문 (2024, 가상연구처)" },
  kinds: [
    { key: "press", label: "보도자료" },
    { key: "news", label: "사내 소식" },
    { key: "video", label: "영상 대본" },
  ],
  press: { title: "선로 배수 영상 판독 연구 결과", subtitle: "", body: ["배수로 막힘을 영상으로 판독하였다.", "시험 구간 12곳에서 견주었다."], contact: "" },
  news: { title: "판독 연구 마무리", body: ["배수로 막힘을 영상으로 판독하였다."] },
  video: { scenes: [{ scene: "현장 전경", caption: "배수로 판독", narration: "배수로 막힘을 판독하였다." }] },
  dropped: 3,
  dropped_notice: "요약문에서 확인되지 않아 뺀 문장·칸 3개 (수치·인용문)",
  ai: { ok: true, called: true, notice: null },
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
    "/healthz": { status: "ok", features: { projects: true, promo: true } },
    "/v1/promo": { promos: [] },
    "/v1/promo/sources": { sources: [ROW] },
    [`/v1/promo/${ID}`]: { promo: PROMO },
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
  it("입력 검사·덧말·편집 모양", () => {
    expect(draftProblem(null, ["press"])).toMatch("공시 요약문을");
    expect(draftProblem("x", [])).toMatch("하나 이상");
    expect(draftProblem("x", ["video"])).toBeNull();
    expect(sourceMeta(ROW)).toBe("2024 · 가상연구처"); // 부서와 같은 표기는 한 번
    expect(sourceMeta({ year: null, department: "", pi: "가상연구처 가나다" })).toBe("연구책임자 가상연구처 가나다");
    expect(linesOf(" 첫 줄 \n\n 둘째   줄 ")).toEqual(["첫 줄", "둘째 줄"]);
    expect(lengthProblem([{ label: "제목", text: "가".repeat(121), max: 120 }])).toMatch("120자");
    expect(pressEdit({ title: " 제목 ", subtitle: "", body: "가\n\n나" })).toEqual({ press: { title: "제목", subtitle: "", body: ["가", "나"] } });
    expect(videoEdit([{ scene: "", caption: "", narration: "" }, { scene: "a", caption: "", narration: "" }])).toEqual({
      video: { scenes: [{ scene: "a", caption: "", narration: "" }] },
    });
    expect(kindHasText(PROMO, "video")).toBe(true);
    expect(kindHasText({ ...PROMO, video: { scenes: [] } }, "video")).toBe(false);
  });
});

describe("메뉴 등록", () => {
  it("연구정보실 묶음의 연구과제 홍보문 — 로그인한 누구나, 문서 종류, 모든 단계의 과제 폴더 동작", () => {
    for (const role of ["guest", "staff", "admin"]) {
      const info = menuView(REG, { role }).groups.find((g) => g.label === "연구정보실");
      expect(info?.items.map((i) => i.label)).toEqual(["연구과제 홍보문"]);
      expect(info?.items[0]?.to).toBe("/promo");
    }
    expect(menuView(REG, { role: "staff", features: { promo: false } }).groups.some((g) => g.label === "연구정보실")).toBe(false);
    expect(feature.docKinds?.[0]?.open({ doc_id: ID, kind: "promo" })).toBe(`/promo/${ID}`);
    const action = feature.projectActions?.[0];
    expect(feature.docKinds?.[0]?.label).toBe("연구과제 홍보문");
    expect(action?.label).toBe("홍보문 만들기");
    expect(action?.to({ id: "p-aaaaaaaaaaaa" })).toBe("/promo?project=p-aaaaaaaaaaaa");
    expect(action?.when).toBeUndefined(); // 모든 과제 단계에서
    expect(feature.adminTabs?.map((t) => t.label)).toEqual(["원문공개 확인"]);
    expect(REG.routes.filter((r) => r.featureId === "promo").every((r) => r.auth === "login")).toBe(true);
  });
});

describe("고르기 (/promo)", () => {
  it("한 자씩 쳐도 찾지 않고 [찾기] → 요약문 고르기 → 갈래 → [초안 만들기] 한 번 (axe 0, 내부 번호 없음)", async () => {
    const { calls, container } = open("/promo", {
      "/v1/promo/ai/draft": (init?: RequestInit) => (init?.method === "POST" ? { promo: PROMO } : problem(405, "")),
    });
    expect(await screen.findByRole("heading", { level: 1, name: "연구과제 홍보문" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "홍보 단계 종료" })).toBeChecked(); // 메뉴로 오면 종료가 기본
    expect(await screen.findByText("아직 만든 홍보문이 없습니다")).toBeInTheDocument();
    const search = screen.getByRole("search", { name: "공시 요약문 찾기" });
    await userEvent.type(within(search).getByLabelText("과제명"), "선로 배수");
    expect(calls.filter((c) => c.url.startsWith("/v1/promo/sources"))).toHaveLength(0); // 치는 동안 찾지 않는다
    await userEvent.click(within(search).getByRole("button", { name: "찾기" }));
    const picker = await screen.findByRole("group", { name: "공시 요약문 고르기" });
    expect(calls.filter((c) => c.url.startsWith("/v1/promo/sources"))).toHaveLength(1);
    expect(calls.find((c) => c.url.startsWith("/v1/promo/sources"))?.url).toBe(`/v1/promo/sources?q=${encodeURIComponent("선로 배수")}`);
    expect(container.textContent).not.toMatch(/alio:|own-zzzz/);
    await expectNoA11yViolations(container);
    // 고르지 않고 누르면 안내
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    expect(screen.getByRole("alert")).toHaveTextContent("공시 요약문을 하나 고르십시오.");
    await userEvent.click(within(picker).getByRole("radio", { name: /선로 배수 영상 판독 연구/ }));
    const kinds = screen.getByRole("group", { name: "만들 글" });
    await userEvent.click(within(kinds).getByRole("checkbox", { name: /사내 소식/ }));
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 영상 판독 연구" })).toBeInTheDocument();
    const posts = calls.filter((c) => c.url === "/v1/promo/ai/draft");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(String(posts[0]?.init?.body))).toEqual({ stage: "final", source_ref: { doc_id: "alio:own-zzzz" }, kinds: ["press", "video"], project_id: null });
  });

  it("고를 것이 없으면 안내, 서버 거절은 배너", async () => {
    open("/promo", {
      "/v1/promo/sources": { sources: [] },
    });
    await userEvent.type(await screen.findByLabelText("과제명"), "없는 과제");
    await userEvent.click(screen.getByRole("button", { name: "찾기" }));
    expect(await screen.findByText(/고를 수 있는 공시 요약문이 없습니다/)).toBeInTheDocument();
  });

  it("직접 보낸 요약문이 거절되면 그 안내가 보인다", async () => {
    open("/promo", {
      "/v1/promo/ai/draft": () => problem(422, "고를 수 없는 요약문입니다 — 완료된 과제의 공시 요약문만 고를 수 있습니다."),
    });
    await userEvent.type(await screen.findByLabelText("과제명"), "선로");
    await userEvent.click(screen.getByRole("button", { name: "찾기" }));
    await userEvent.click(await screen.findByRole("radio", { name: /선로 배수/ }));
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("공시 요약문만 고를 수 있습니다");
  });
});

describe("초안 화면 (/promo/:id)", () => {
  it("맨 위 안내·근거·갈래별 탭·영상 대본 표·문의처 빈칸 (axe 0)", async () => {
    const { container } = open(`/promo/${ID}`);
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 영상 판독 연구" })).toBeInTheDocument();
    const notice = screen.getByRole("status", { name: "초안 안내" });
    expect(notice).toHaveTextContent("초안 — 홍보 담당 확인 전 배포하지 마십시오");
    expect(notice).toHaveTextContent("근거: 「선로 배수 영상 판독 연구」 공시 요약문 (2024, 가상연구처)");
    expect(notice).toHaveTextContent("뺀 문장·칸 3개");
    const tabs = screen.getByRole("tablist", { name: "갈래" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["보도자료", "사내 소식", "영상 대본"]);
    const press = screen.getByTestId("promo-press");
    expect(press).toHaveTextContent("선로 배수 영상 판독 연구 결과");
    expect(press).toHaveTextContent("비어 있음 — 직접 적어 주십시오"); // 부제가 빈칸
    expect(press).toHaveTextContent("빈칸 — 홍보 담당이 적습니다"); // 문의처
    await expectNoA11yViolations(container);
    await userEvent.click(within(tabs).getByRole("tab", { name: "영상 대본" }));
    const table = screen.getByRole("table", { name: "영상 대본" });
    expect(within(table).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["번호", "화면", "자막", "내레이션"]);
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(container.textContent).not.toMatch(/\brun\b/i);
  });

  it("[고치기] — 치는 동안 저장하지 않고 [저장]에서 한 번, 새 수치 거절은 안내", async () => {
    const saved: Promo = { ...PROMO, version: 2, edited: true, news: { title: "고친 소식 제목", body: ["고친 문장이다."] } };
    let n = 0;
    const { calls } = open(`/promo/${ID}`, {
      [`/v1/promo/${ID}`]: (init?: RequestInit) => {
        if (init?.method !== "PUT") return { promo: PROMO };
        n += 1;
        return n === 1 ? problem(422, "요약문에 없는 수치가 있습니다 — '99%'.") : { promo: saved, saved: true };
      },
    });
    await screen.findByRole("heading", { level: 1, name: "선로 배수 영상 판독 연구" });
    await userEvent.click(screen.getByRole("tab", { name: "사내 소식" }));
    await userEvent.click(screen.getByRole("button", { name: "사내 소식 고치기" }));
    const editor = screen.getByRole("group", { name: "사내 소식 고치기" });
    const title = within(editor).getByLabelText("사내 소식 제목");
    await userEvent.clear(title);
    await userEvent.type(title, "고친 소식 제목");
    const body = within(editor).getByLabelText("사내 소식 본문");
    await userEvent.clear(body);
    await userEvent.type(body, "정확도 99%다.");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);
    await userEvent.click(within(editor).getByRole("button", { name: "저장" }));
    expect(await within(editor).findByRole("alert")).toHaveTextContent("요약문에 없는 수치가 있습니다");
    await userEvent.clear(body);
    await userEvent.type(body, "고친 문장이다.");
    await userEvent.click(within(editor).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(screen.getByTestId("promo-news")).toHaveTextContent("고친 문장이다."));
    const puts = calls.filter((c) => c.init?.method === "PUT");
    expect(puts).toHaveLength(2);
    expect(JSON.parse(String(puts[1]?.init?.body))).toEqual({ base_version: 1, news: { title: "고친 소식 제목", body: ["고친 문장이다."] } });
  });

  it("AI 실패 안내, 공유로 연 초안은 고치기가 없다", async () => {
    const failed: Promo = {
      ...PROMO,
      press: { title: "", subtitle: "", body: [], contact: "" },
      ai: { ok: false, called: true, notice: "AI 초안을 만들지 못했습니다 (호출 실패). 빈 칸에 직접 적거나 [다시 만들기]를 눌러 주십시오." },
    };
    const r = open(`/promo/${ID}`, { [`/v1/promo/${ID}`]: { promo: failed } });
    expect(await screen.findByRole("alert")).toHaveTextContent("AI 초안을 만들지 못했습니다");
    r.unmount();
    open(`/promo/${ID}`, { [`/v1/promo/${ID}`]: { promo: { ...PROMO, shared: true, editable: false } } });
    await screen.findByRole("heading", { level: 1, name: "선로 배수 영상 판독 연구" });
    expect(screen.queryByRole("button", { name: /고치기/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "다시 만들기" })).toBeNull();
    expect(screen.getByRole("button", { name: "한글 파일 내려받기" })).toBeInTheDocument();
  });

  it("고친 글이 있으면 [다시 만들기] 앞에 확인 창, AI 가 실패하면 지금 글 그대로 + 안내", async () => {
    const edited: Promo = { ...PROMO, version: 2, edited: true, press: { ...PROMO.press!, title: "고친 제목" } };
    const { calls } = open(`/promo/${ID}`, {
      [`/v1/promo/${ID}`]: { promo: edited },
      [`/v1/promo/${ID}/ai/redraft`]: () => problem(503, "AI 초안을 다시 만들지 못했습니다. 지금 글은 그대로 두었습니다 — 잠시 뒤 다시 눌러 주십시오."),
    });
    await screen.findByRole("heading", { level: 1, name: "선로 배수 영상 판독 연구" });
    await userEvent.click(screen.getByRole("button", { name: "다시 만들기" }));
    const dialog = await screen.findByRole("dialog", { name: "고친 글이 있습니다" });
    expect(calls.filter((c) => c.url.endsWith("/ai/redraft"))).toHaveLength(0); // 확인 전에는 보내지 않는다
    await userEvent.click(within(dialog).getByRole("button", { name: "다시 만들기" }));
    expect(await screen.findByText(/지금 글은 그대로 두었습니다/)).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/ai/redraft"))).toHaveLength(1);
    expect(screen.getByTestId("promo-press")).toHaveTextContent("고친 제목");
  });
});

// ── 시작·중간·종료 (ADR 0106 덧붙임) ─────────────────────
const PID = "p-aaaaaaaaaaaa";
const NONE = { patent: "none" as const, on: false, title: null, text: null, filed_notice: null };
const CAUTION = {
  patent: "caution" as const,
  on: true,
  title: "출원 전 기술 세부 내용 공개 주의",
  text: "특허 출원 전에는 기술 방법의 세부를 홍보문에 넣지 마십시오.",
  filed_notice: null,
};
const STAGES_OUT: StageOptions = {
  project: { id: PID, title: "지어낸 배수 점검 과제" },
  project_stage: "proposal",
  default_stage: "start",
  stages: [
    { stage: "start", label: "시작", sources: [{ ref: { doc_id: "d-bbbbbbbbbbbb" }, kind: "research_plan", kind_label: "연구계획서", title: "지어낸 계획서" }], ask: [], ask_notice: null, empty: [], empty_notice: null, missing: null, caution: CAUTION, confirm_needed: true, summary_confirm_needed: null },
    { stage: "interim", label: "중간", sources: [], ask: [], ask_notice: null, empty: [], empty_notice: null, missing: "이 과제에는 중간 홍보문을 만들 문서가 없습니다.", caution: CAUTION, confirm_needed: true, summary_confirm_needed: null },
    { stage: "final", label: "종료", sources: [], ask: [], ask_notice: null, empty: [], empty_notice: null, missing: "연구완료보고서가 없습니다.", caution: NONE, confirm_needed: true, summary_confirm_needed: false },
  ],
};
const STARTED: Promo = {
  ...PROMO,
  stage: "start",
  stage_label: "시작",
  stage_line: "홍보 단계: 시작",
  basis: "project",
  project_id: PID,
  caution: { ...CAUTION, method_warning: "기술 세부로 보이는 낱말: 점군" },
  confirm: { needed: true, confirmed: false, label: "홍보해도 되는 과제임을 확인했습니다" },
};

describe("단계 규칙 (화면)", () => {
  it("기본 단계·입력 문제·내려받기 막힘", () => {
    expect(initialStage(undefined, false)).toBe("final");
    expect(initialStage(undefined, true)).toBe("start");
    expect(initialStage(STAGES_OUT, true)).toBe("start");
    expect(projectDraftProblem("start", "", ["x"], ["press"])).toMatch("과제를 골라야");
    expect(projectDraftProblem("start", PID, [], ["press"])).toMatch("자료를 하나 이상");
    expect(projectDraftProblem("interim", PID, ["x"], [])).toMatch("만들 글을");
    expect(projectDraftProblem("start", PID, ["x"], ["news"])).toBeNull();
    expect(downloadBlocked(STARTED)).toMatch("확인한 뒤");
    expect(downloadBlocked({ confirm: { needed: true, confirmed: true, label: "" } })).toBeNull();
    expect(downloadBlocked(PROMO)).toBeNull();
  });
});

describe("과제 폴더에서 (/promo?project=)", () => {
  it("기본 단계(시작) 표시·특허 경고·자료·형식 → [초안 만들기] 한 번, 단계 바꾸기", async () => {
    const { calls, container } = open(`/promo?project=${PID}`, {
      "/v1/promo/stages": STAGES_OUT,
      [`/v1/promo/${ID}`]: { promo: STARTED },
      "/v1/promo/ai/draft": (init?: RequestInit) => (init?.method === "POST" ? { promo: STARTED } : problem(405, "")),
    });
    expect(await screen.findByText(/과제 단계에 맞춰 '시작'을 골라 두었습니다/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "홍보 단계 시작" })).toBeChecked();
    expect(screen.getByRole("status", { name: "특허 안내" })).toHaveTextContent("출원 전 기술 세부 내용 공개 주의");
    const picked = screen.getByRole("group", { name: "자료 고르기" });
    expect(within(picked).getByRole("checkbox", { name: /연구계획서/ })).toBeChecked();
    expect(container.textContent).not.toMatch(/d-bbbbbbbbbbbb/);
    await expectNoA11yViolations(container);
    // 중간으로 바꾸면 자료가 없다는 안내
    await userEvent.click(screen.getByRole("radio", { name: "홍보 단계 중간" }));
    expect(screen.getByText(/중간 홍보문을 만들 문서가 없습니다/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "홍보 단계 시작" }));
    await userEvent.click(within(screen.getByRole("group", { name: "만들 글" })).getByRole("checkbox", { name: /영상 대본/ }));
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    expect(await screen.findByText("홍보 단계: 시작")).toBeInTheDocument();
    const posts = calls.filter((c) => c.url === "/v1/promo/ai/draft");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(String(posts[0]?.init?.body))).toEqual({
      stage: "start",
      kinds: ["press", "news"],
      project_id: PID,
      source_docs: ["d-bbbbbbbbbbbb"],
    });
  });

  it("출원 완료 표시 과제는 종료 단계에서도 안내 한 줄", async () => {
    const FILED = { patent: "filed_notice" as const, on: false, title: null, text: null, filed_notice: "출원 이후 추가된 개선 내용은 공개 전 확인" };
    const done: StageOptions = { ...STAGES_OUT, default_stage: "final", stages: STAGES_OUT.stages.map((r) => ({ ...r, caution: FILED })) };
    open(`/promo?project=${PID}`, { "/v1/promo/stages": done });
    expect(await screen.findByTestId("promo-filed-notice")).toHaveTextContent("출원 이후 추가된 개선 내용은 공개 전 확인");
    expect(screen.getByRole("radio", { name: "홍보 단계 종료" })).toBeChecked();
    expect(screen.queryByTestId("promo-caution")).toBeNull();
  });

  it("중간·완료를 모르는 보고서는 묻고, 고른 값을 함께 보낸다", async () => {
    expect(askedSources("interim", { a: "interim", b: "final" })).toEqual(["a"]);
    expect(askedSources("final", { a: "interim", b: "final" })).toEqual(["b"]);
    expect(askedSources("start", { a: "interim" })).toEqual([]);
    const ask = { ref: { doc_id: "d-cccccccccccc" }, kind: "report" as const, kind_label: "보고서", title: "연구완료 (중간) 보고서" };
    const running: StageOptions = {
      ...STAGES_OUT,
      default_stage: "interim",
      stages: STAGES_OUT.stages.map((r) =>
        r.stage === "start" ? r : { ...r, ask: [ask], ask_notice: "중간 보고서인지 완료 보고서인지 고르십시오.", missing: null },
      ),
    };
    const { calls, container } = open(`/promo?project=${PID}`, {
      "/v1/promo/stages": running,
      [`/v1/promo/${ID}`]: { promo: STARTED },
      "/v1/promo/ai/draft": (init?: RequestInit) => (init?.method === "POST" ? { promo: STARTED } : problem(405, "")),
    });
    const asked = await screen.findByTestId("promo-ask-phase");
    expect(asked).toHaveTextContent("중간 보고서인지 완료 보고서인지 고르십시오.");
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    expect(screen.getByRole("alert")).toHaveTextContent("자료를 하나 이상");
    await userEvent.click(within(asked).getByRole("radio", { name: "중간 보고서" }));
    await expectNoA11yViolations(container);
    await userEvent.click(screen.getByRole("button", { name: "초안 만들기" }));
    await screen.findByText("홍보 단계: 시작");
    const post = calls.find((c) => c.url === "/v1/promo/ai/draft");
    expect(JSON.parse(String(post?.init?.body))).toMatchObject({
      stage: "interim",
      source_docs: ["d-cccccccccccc"],
      report_phases: { "d-cccccccccccc": "interim" },
    });
  });

  it("메뉴로 와서 시작을 고르면 과제를 고르게 한다", async () => {
    open("/promo", { "/v1/projects": { projects: [{ id: PID, title: "지어낸 배수 점검 과제" }] }, "/v1/promo/stages": STAGES_OUT });
    await userEvent.click(await screen.findByRole("radio", { name: "홍보 단계 시작" }));
    expect(screen.queryByRole("search", { name: "공시 요약문 찾기" })).toBeNull();
    await userEvent.selectOptions(await screen.findByLabelText("과제"), PID);
    expect(await screen.findByRole("group", { name: "자료 고르기" })).toBeInTheDocument();
  });

  it("공시 요약문 목록 아래 원문공개 여부를 알 수 없어 뺀 건수", async () => {
    open("/promo", { "/v1/promo/sources": { sources: [ROW], hidden: 2, hidden_notice: "원문공개 여부를 알 수 없어 뺀 요약문 2건" } });
    await userEvent.type(await screen.findByLabelText("과제명"), "선로");
    await userEvent.click(screen.getByRole("button", { name: "찾기" }));
    expect(await screen.findByTestId("promo-hidden")).toHaveTextContent("뺀 요약문 2건");
  });
});

describe("초안 화면 — 첫 줄·공개 확인·특허 안내", () => {
  it("확인 전에는 내려받기 막힘 → 체크하면 서버에 남기고 풀린다 (axe 0)", async () => {
    let confirmed = false;
    const { calls, container } = open(`/promo/${ID}`, {
      [`/v1/promo/${ID}`]: { promo: STARTED },
      [`/v1/promo/${ID}/confirm`]: (init?: RequestInit) => {
        confirmed = JSON.parse(String(init?.body)).ok;
        return { promo: { ...STARTED, confirm: { ...STARTED.confirm, confirmed } }, saved: true };
      },
    });
    expect(await screen.findByTestId("promo-stage-line")).toHaveTextContent("홍보 단계: 시작");
    expect(screen.getByRole("status", { name: "특허 안내" })).toHaveTextContent("출원 전 기술 세부 내용 공개 주의");
    expect(screen.getByTestId("promo-method-warning")).toHaveTextContent("기술 세부로 보이는 낱말: 점군");
    const download = screen.getByRole("button", { name: "한글 파일 내려받기" });
    expect(download).toBeDisabled();
    expect(screen.getByText("홍보해도 되는 과제인지 확인한 뒤 내려받을 수 있습니다.")).toBeInTheDocument();
    await expectNoA11yViolations(container);
    await userEvent.click(screen.getByRole("checkbox", { name: "홍보해도 되는 과제임을 확인했습니다" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "한글 파일 내려받기" })).toBeEnabled());
    expect(calls.filter((c) => c.url.endsWith("/confirm"))).toHaveLength(1);
    expect(confirmed).toBe(true);
  });

  it("출원 완료 표시면 경고 대신 안내 한 줄", async () => {
    const filed: Promo = { ...STARTED, caution: { patent: "filed_notice", on: false, title: null, text: null, filed_notice: "출원 이후 추가된 개선 내용은 공개 전 확인", method_warning: null } };
    open(`/promo/${ID}`, { [`/v1/promo/${ID}`]: { promo: filed } });
    expect(await screen.findByTestId("promo-filed-notice")).toHaveTextContent("출원 이후 추가된 개선 내용은 공개 전 확인");
    expect(screen.queryByText("출원 전 기술 세부 내용 공개 주의")).toBeNull();
  });

  it("기존 문서(종료·공시 요약문)는 확인 없이 내려받기", async () => {
    open(`/promo/${ID}`);
    expect(await screen.findByTestId("promo-stage-line")).toHaveTextContent("홍보 단계: 종료");
    expect(screen.queryByTestId("promo-confirm")).toBeNull();
    expect(screen.getByRole("button", { name: "한글 파일 내려받기" })).toBeEnabled();
  });
});

describe("검토 반영 — 단계 경고·내용 없는 보고서", () => {
  it("사람이 고친 글의 단계 규칙 경고를 보인다", async () => {
    open(`/promo/${ID}`, { [`/v1/promo/${ID}`]: { promo: { ...STARTED, stage_warning: "시작 단계에 맞지 않는 결과·성과 표현으로 보이는 글: 「판독 기술을 개발했다.」" } } });
    expect(await screen.findByTestId("promo-stage-warning")).toHaveTextContent("판독 기술을 개발했다.");
  });

  it("내용이 없는 보고서는 홍보문 자료로 쓰이지 않는다고 알린다", async () => {
    const empty = { ref: { doc_id: "d-ffffffffffff" }, kind: "report" as const, kind_label: "보고서", title: "지어낸 중간 보고서" };
    const opts: StageOptions = {
      ...STAGES_OUT,
      default_stage: "interim",
      stages: STAGES_OUT.stages.map((r) => (r.stage === "interim" ? { ...r, empty: [empty], empty_notice: "내용이 없어 홍보문 자료로 쓰이지 않습니다" } : r)),
    };
    open(`/promo?project=${PID}`, { "/v1/promo/stages": opts });
    expect(await screen.findByTestId("promo-empty-reports")).toHaveTextContent("지어낸 중간 보고서 — 내용이 없어 홍보문 자료로 쓰이지 않습니다");
  });
});

describe("관리자 탭 — 원문공개 확인", () => {
  const row = (n: number, title: string, extra: Partial<DisclosureRow> = {}): DisclosureRow => ({
    ref: { doc_id: `alio:x-${n}` },
    title,
    year: 2023,
    department: "가상연구처",
    on: false,
    on_since: null,
    source: null,
    locked: false,
    note: null,
    alio: null,
    ...extra,
  });
  // 연구기간 끝 연도로 맞춘 항목(확인 안내 없음)
  const ALIO: DisclosureAlio = {
    kind: "summary",
    kind_label: "알리오 요약 자료",
    number: "F-2024-7",
    year: 2024,
    basis: "period",
    year_label: "연구 종료 2024",
    years_line: "요약문 연구 종료 2024 · 알리오 연구 종료 2024",
    check_note: null,
    status: "closed",
    status_label: "비공개",
  };
  const CHECK = "공시 연도 기준 — 같은 제목의 다른 해 과제가 아닌지 확인해 주십시오";
  // 공시 연도 기준으로 맞춘 항목(공시 목록 줄)
  const BY_PUBLISHED: DisclosureAlio = {
    kind: "catalog",
    kind_label: "알리오 공시 목록",
    number: "F-2025-3",
    year: 2025,
    basis: "published",
    year_label: "공시 2025",
    years_line: "요약문 연구 종료 2024 · 알리오 공시 2025",
    check_note: CHECK,
    status: "open",
    status_label: "공개",
  };
  const COUNTS = { matched_open: 0, matched_closed: 0, ambiguous: 0, unmatched: 0, turned_on: 0, locked: 0, turned_off: 0, admin_conflict: 0, kept_off: 0, awaiting_pick: 0 };
  const listOf = (rows: DisclosureRow[], extra: Partial<DisclosureList> = {}): DisclosureList => ({
    rows,
    ...recount(rows),
    alio_items: 2,
    alio_seen: 2,
    alio_notice: null,
    broken_notice: null,
    ...extra,
  });
  const open = (routes: Parameters<typeof mockFetch>[0]) => {
    setSession("c1", "admin", "관리자");
    const fetched = mockFetch(routes);
    return { ...fetched, ...renderWithProviders(<DisclosureTab />, { route: "/admin?tab=promo-disclosure" }) };
  };
  const bodyOf = (call?: { init?: RequestInit }) => JSON.parse(String(call?.init?.body)) as Record<string, unknown>;

  it("목록·건수, 줄의 [켜기]는 한 건을 서버에 남긴다", async () => {
    const one = row(1, "지어낸 요약문");
    const list = listOf([one]);
    const { calls, container } = open({
      "/v1/promo/admin/disclosure": (init?: RequestInit) =>
        init?.method === "POST" ? { row: { ...one, on: true, on_since: "2026-12-21", source: "admin", note: "관리자가 켬" } } : list,
    });
    expect(await screen.findByTestId("promo-disclosure-counts")).toHaveTextContent("모두 1건 · 공개 확인 켬 0건 · 목록에서 빠짐 1건");
    expect(screen.getByTestId("promo-disclosure-alio-counts")).toHaveTextContent("알리오 자료로 켬 0건 · 알리오에서 비공개 확인 0건 · 공개 여부가 적힌 알리오 자료 2건");
    expect(container.textContent).not.toMatch(/alio:/);
    await userEvent.click(screen.getByRole("button", { name: "지어낸 요약문 공개 확인 켜기" }));
    await waitFor(() => expect(screen.getByTestId("promo-disclosure-counts")).toHaveTextContent("공개 확인 켬 1건"));
    expect(screen.getByText(/공개 확인 켬 \(2026-12-21\) · 관리자가 켬/)).toBeInTheDocument();
    const post = calls.find((c) => c.init?.method === "POST");
    expect(bodyOf(post)).toEqual({ doc_id: "alio:x-1", on: true });
    await expectNoA11yViolations(container);
  });

  it("찾아서 보이는 것을 모두 고르고 한꺼번에 켠다 — 확인 창, 건너뛴 것은 안내로", async () => {
    const rows = [
      row(1, "지어낸 배수 요약문"),
      row(2, "지어낸 배수 점검 요약문"),
      row(3, "지어낸 신호 요약문"),
      row(4, "지어낸 배수 비공개 요약문", { locked: true, source: "alio", note: "알리오에서 비공개 확인(켤 수 없음)", alio: ALIO }),
    ];
    const list = listOf(rows);
    const after = rows.map((r) => (r.locked || r.title.includes("신호") ? r : { ...r, on: true, on_since: "2026-12-22", source: "admin" as const, note: "관리자가 켬" }));
    const bulk: DisclosureBulk = { ...listOf(after), changed: 2, same: 0, skipped: { locked: 0, not_unknown: 0, missing: 0 }, skipped_count: 0, notice: "공개 확인 2건을 켰습니다." };
    const { calls, container } = open({
      "/v1/promo/admin/disclosure": (init?: RequestInit) => (init?.method === "POST" ? bulk : list),
    });
    expect(await screen.findByTestId("promo-disclosure-counts")).toHaveTextContent("모두 4건 · 공개 확인 켬 0건 · 목록에서 빠짐 4건");
    // 잠긴 줄: 고를 수 없고 켜기 단추가 없다. 알리오 항목은 종류·공시 번호·연도·공개 여부로만
    expect(screen.getByRole("checkbox", { name: "지어낸 배수 비공개 요약문" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "지어낸 배수 비공개 요약문 공개 확인 켜기" })).toBeNull();
    expect(screen.getByText("알리오 요약 자료 · 공시 번호 F-2024-7 · 연구 종료 2024 · 비공개")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "고른 0건 공개 확인 켜기" })).toBeDisabled();
    // 한 자씩 쳐도 서버에 묻지 않는다(화면에서만 거른다)
    await userEvent.type(screen.getByRole("textbox", { name: "요약문 찾기" }), "배수");
    expect(screen.getAllByTestId("promo-disclosure-row")).toHaveLength(3);
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "보이는 것 모두 고르기" }));
    expect(screen.getByTestId("promo-disclosure-picked")).toHaveTextContent("보이는 3건 · 고른 2건"); // 잠긴 줄은 빠진다
    await userEvent.click(screen.getByRole("button", { name: "고른 2건 공개 확인 켜기" }));
    const dialog = await screen.findByRole("dialog", { name: "고른 2건의 공개 확인을 켤까요?" });
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0); // 확인 전에는 보내지 않는다
    // 확인 창에 고른 제목이 보인다(잠긴 줄은 없다)
    const titles = within(dialog).getByTestId("promo-disclosure-confirm-titles");
    expect(within(titles).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["지어낸 배수 요약문", "지어낸 배수 점검 요약문"]);
    expect(within(dialog).queryByText(/^외 \d+건$/)).toBeNull();
    await userEvent.click(within(dialog).getByRole("button", { name: "켜기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent("공개 확인 2건을 켰습니다.");
    expect(bodyOf(calls.find((c) => c.init?.method === "POST"))).toEqual({ doc_ids: ["alio:x-1", "alio:x-2"], on: true });
    expect(screen.getByTestId("promo-disclosure-counts")).toHaveTextContent("모두 4건 · 공개 확인 켬 2건 · 목록에서 빠짐 2건");
    expect(screen.getByTestId("promo-disclosure-picked")).toHaveTextContent("고른 0건");
    expect(container.textContent).not.toMatch(/alio:/);
    await expectNoA11yViolations(container);
  });

  it("확인 창은 고른 제목을 5개까지 보이고 나머지는 '외 n건'", async () => {
    const rows = Array.from({ length: 7 }, (_, i) => row(i + 1, `지어낸 요약문 ${i + 1}`));
    open({ "/v1/promo/admin/disclosure": listOf(rows) });
    await userEvent.click(await screen.findByRole("button", { name: "보이는 것 모두 고르기" }));
    await userEvent.click(screen.getByRole("button", { name: "고른 7건 공개 확인 끄기" }));
    const dialog = await screen.findByRole("dialog", { name: "고른 7건의 공개 확인을 끌까요?" });
    expect(within(within(dialog).getByTestId("promo-disclosure-confirm-titles")).getAllByRole("listitem")).toHaveLength(5);
    expect(within(dialog).getByText("외 2건")).toBeInTheDocument();
    expect(pickedTitles(rows, ["alio:x-2", "alio:x-9"])).toEqual({ titles: ["지어낸 요약문 2"], more: 0 });
    expect(pickedTitles([row(1, "")], ["alio:x-1"]).titles).toEqual(["제목 없는 요약문"]);
  });

  it("[알리오 자료로 채우기] — 미리보기(저장 없음) 뒤 눌러야 채운다", async () => {
    const [first, second] = [row(1, "지어낸 요약문 하나"), row(2, "지어낸 요약문 둘")];
    const rows = [first, second];
    const filledRows: DisclosureRow[] = [
      { ...first, on: true, on_since: "2026-12-22", source: "alio", note: "알리오에서 공개 확인", alio: { ...ALIO, status: "open", status_label: "공개" } },
      second,
    ];
    const fill = (applied: boolean): DisclosureFill => ({
      ...listOf(applied ? filledRows : rows),
      applied,
      fill: { ...COUNTS, matched_open: 1, ambiguous: 1, turned_on: 1 },
      preview: {
        open: [
          {
            ref: { doc_id: "alio:x-1" },
            needs_pick: false,
            title: "지어낸 요약문 하나",
            year: 2023,
            department: "가상연구처",
            action: "새로 켬",
            alio: { ...ALIO, status: "open", status_label: "공개", title: "지어낸 요약문 하나." },
          },
        ],
        closed: [],
        ambiguous: [{ title: "지어낸 요약문 둘", year: 2023, department: "가상연구처", reason: "제목과 연도가 같은 알리오 항목이 둘 이상입니다", candidates: 2 }],
        truncated: false,
      },
      notice: applied ? "공개 확인 1건을 켜고 0건을 비공개로 잠갔습니다." : "알리오 자료와 확실히 맞는 요약문 가운데 1건을 켜고 0건을 비공개로 잠급니다.",
    });
    let gets = 0;
    const { calls } = open({
      "/v1/promo/admin/disclosure/fill": (init?: RequestInit) => fill(bodyOf({ init }).apply === true),
      "/v1/promo/admin/disclosure": () => listOf(gets++ === 0 ? rows : filledRows),
    });
    await userEvent.click(await screen.findByRole("button", { name: "알리오 자료로 채우기" }));
    const dialog = await screen.findByRole("dialog", { name: "알리오 자료로 채우기" });
    expect(await within(dialog).findByTestId("promo-disclosure-fill-notice")).toHaveTextContent("1건을 켜고 0건을 비공개로 잠급니다");
    expect(within(dialog).getByTestId("promo-disclosure-fill-counts")).toHaveTextContent("공개로 맞은 것 1건 · 비공개로 맞은 것 0건 · 후보가 여럿이라 맞추지 않은 것 1건");
    expect(within(dialog).getByText(/맞춘 알리오 항목: 「지어낸 요약문 하나.」 알리오 요약 자료 · 공시 번호 F-2024-7 · 연구 종료 2024 · 공개/)).toBeInTheDocument();
    // 연구기간 끝 연도로 맞춘 줄에는 고르는 칸도 확인 안내도 없다
    expect(within(dialog).queryByRole("checkbox")).toBeNull();
    expect(within(dialog).queryByText(/공시 연도 기준/)).toBeNull();
    expect(within(dialog).getByText(/제목과 연도가 같은 알리오 항목이 둘 이상입니다/)).toBeInTheDocument();
    const fills = () => calls.filter((c) => c.url.endsWith("/fill")).map((c) => bodyOf(c));
    expect(fills()).toEqual([{ apply: false }]); // 미리보기만 했다
    await userEvent.click(within(dialog).getByRole("button", { name: "1건 채우기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent("공개 확인 1건을 켜고 0건을 비공개로 잠갔습니다.");
    expect(fills()).toEqual([{ apply: false }, { apply: true, doc_ids: [] }]);
    await waitFor(() => expect(screen.getByTestId("promo-disclosure-alio-counts")).toHaveTextContent("알리오 자료로 켬 1건"));
    expect(screen.getByText(/공개 확인 켬 \(2026-12-22\) · 알리오에서 공개 확인/)).toBeInTheDocument();
  });

  it("공시 연도 기준으로 맞춘 줄은 연도의 기준·확인 안내가 보이고, 고른 것만 채운다(기본은 고르지 않음)", async () => {
    const rows = [row(1, "지어낸 요약문 하나"), row(2, "지어낸 요약문 둘"), row(3, "지어낸 요약문 셋")];
    const line = (n: number, title: string, alio: DisclosureAlio, needsPick: boolean, action: string) => ({
      ref: { doc_id: `alio:x-${n}` },
      needs_pick: needsPick,
      title,
      year: 2024,
      department: "가상연구처",
      action,
      alio: { ...alio, title },
    });
    const fill = (applied: boolean): DisclosureFill => ({
      ...listOf(rows),
      applied,
      fill: { ...COUNTS, matched_open: 2, matched_closed: 1, turned_on: 1, awaiting_pick: 2 },
      preview: {
        open: [line(1, "지어낸 요약문 하나", { ...ALIO, status: "open", status_label: "공개" }, false, "새로 켬"), line(2, "지어낸 요약문 둘", BY_PUBLISHED, true, "고르면 켬")],
        closed: [line(3, "지어낸 요약문 셋", { ...BY_PUBLISHED, year: 2024, year_label: "공시 2024", years_line: "요약문 연구 종료 2024 · 알리오 공시 2024", status: "closed", status_label: "비공개" }, true, "고르면 잠금(비공개)")],
        ambiguous: [],
        truncated: false,
      },
      notice: applied ? "공개 확인 2건을 켜고 0건을 비공개로 잠갔습니다." : "알리오 자료와 확실히 맞는 요약문 가운데 1건을 켜고 0건을 비공개로 잠급니다. 공시 연도 기준이라 골라야 채우는 것 2건.",
    });
    const { calls, container } = open({
      "/v1/promo/admin/disclosure/fill": (init?: RequestInit) => fill(bodyOf({ init }).apply === true),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    await userEvent.click(await screen.findByRole("button", { name: "알리오 자료로 채우기" }));
    const dialog = await screen.findByRole("dialog", { name: "알리오 자료로 채우기" });
    expect(await within(dialog).findByTestId("promo-disclosure-fill-pick")).toHaveTextContent("공시 연도 기준으로 맞춘 요약문 2건은 같은 제목의 다른 해 과제일 수 있어 자동으로 채우지 않습니다");
    // 연도의 기준과, 요약문의 연구 종료 연도가 나란히 보인다
    expect(within(dialog).getByText(/알리오 공시 목록 · 공시 번호 F-2025-3 · 공시 2025 · 공개/)).toBeInTheDocument();
    expect(within(dialog).getByText(`요약문 연구 종료 2024 · 알리오 공시 2025 — ${CHECK}`)).toBeInTheDocument();
    expect(within(dialog).getAllByText(new RegExp(CHECK))).toHaveLength(2); // 공시 연도 기준 두 줄에만
    // 고르는 칸은 공시 연도 기준 줄에만 있고, 기본은 고르지 않은 상태
    const boxes = within(dialog).getAllByRole("checkbox");
    expect(boxes).toHaveLength(2);
    for (const box of boxes) expect(box).not.toBeChecked();
    expect(within(dialog).getByRole("button", { name: "1건 채우기" })).toBeEnabled(); // 연구기간 기준 1건만
    await userEvent.click(within(dialog).getByRole("checkbox", { name: /지어낸 요약문 둘/ }));
    expect(within(dialog).getByTestId("promo-disclosure-fill-pick")).toHaveTextContent("고른 1건");
    await userEvent.click(within(dialog).getByRole("button", { name: "2건 채우기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent("공개 확인 2건을 켜고");
    const fills = calls.filter((c) => c.url.endsWith("/fill")).map((c) => bodyOf(c));
    expect(fills).toEqual([{ apply: false }, { apply: true, doc_ids: ["alio:x-2"] }]); // 고른 것만 보낸다
    expect(container.textContent).not.toMatch(/alio:/);
  });

  it("관리자 목록의 맞춘 줄에도 공시 연도 기준이면 확인 안내가 보인다", async () => {
    const rows = [
      row(1, "지어낸 요약문 하나", { on: true, on_since: "2026-12-22", source: "alio", note: "알리오에서 공개 확인", alio: BY_PUBLISHED }),
      row(2, "지어낸 요약문 둘", { on: true, on_since: "2026-12-22", source: "alio", note: "알리오에서 공개 확인", alio: { ...ALIO, status: "open", status_label: "공개" } }),
    ];
    open({ "/v1/promo/admin/disclosure": listOf(rows) });
    expect(await screen.findByText("알리오 공시 목록 · 공시 번호 F-2025-3 · 공시 2025 · 공개")).toBeInTheDocument();
    expect(screen.getAllByText(`요약문 연구 종료 2024 · 알리오 공시 2025 — ${CHECK}`)).toHaveLength(1);
    expect(screen.getByText("알리오 요약 자료 · 공시 번호 F-2024-7 · 연구 종료 2024 · 공개")).toBeInTheDocument();
  });

  it("알리오 자료가 없으면 안내하고 채울 것이 없다", async () => {
    const NO_ALIO = "앱에 들어온 알리오 자료가 없습니다 — 원문 공개 여부 열이 있는 알리오 공시 목록(CSV)을 넣은 뒤 다시 눌러 주십시오.";
    const list = listOf([row(1, "지어낸 요약문")], { alio_items: 0, alio_seen: 0, alio_notice: NO_ALIO });
    const empty: DisclosureFill = {
      ...list,
      applied: false,
      fill: { ...COUNTS, unmatched: 1 },
      preview: { open: [], closed: [], ambiguous: [], truncated: false },
      notice: "새로 채울 요약문이 없습니다.",
    };
    const { calls } = open({ "/v1/promo/admin/disclosure/fill": empty, "/v1/promo/admin/disclosure": list });
    expect(await screen.findByText(NO_ALIO)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "알리오 자료로 채우기" }));
    const dialog = await screen.findByRole("dialog", { name: "알리오 자료로 채우기" });
    expect(await within(dialog).findByTestId("promo-disclosure-fill-notice")).toHaveTextContent("새로 채울 요약문이 없습니다.");
    expect(within(dialog).getByText(NO_ALIO)).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "채울 것 없음" })).toBeDisabled();
    expect(calls.filter((c) => c.url.endsWith("/fill"))).toHaveLength(1);
  });

  it("화면 규칙 — 찾기·건수 다시 세기·알리오 항목 한 줄", () => {
    const head = row(1, "지어낸 배수 요약문", { on: true, source: "alio" });
    const rows = [
      head,
      row(2, "Track 점검 요약문", { year: 2021, department: "다른연구처", on: true, source: "admin" }),
      row(3, "지어낸 신호 요약문", { locked: true, source: "alio" }),
    ];
    expect(filterRows(rows, "").length).toBe(3);
    expect(filterRows(rows, " 배 수 ").map((r) => r.title)).toEqual(["지어낸 배수 요약문"]);
    expect(filterRows(rows, "track").length).toBe(1);
    expect(filterRows(rows, "2021").length).toBe(1);
    expect(filterRows(rows, "다른연구처").length).toBe(1);
    expect(recount(rows)).toEqual({ count: 3, on_count: 2, hidden_count: 1, auto_on_count: 1, alio_closed_count: 1 });
    const next = withRow(listOf(rows), { ...head, on: false, source: "admin" });
    expect([next.on_count, next.hidden_count, next.auto_on_count]).toEqual([1, 2, 0]);
    expect(alioLine(null)).toBe("");
    expect(alioLine({ ...ALIO, number: "", year: null, year_label: "" })).toBe("알리오 요약 자료 · 비공개");
    expect(alioLine(BY_PUBLISHED)).toBe("알리오 공시 목록 · 공시 번호 F-2025-3 · 공시 2025 · 공개"); // 연도에 그 기준이 붙는다
    expect(alioCheckLine(BY_PUBLISHED)).toBe(`요약문 연구 종료 2024 · 알리오 공시 2025 — ${CHECK}`);
    expect(alioCheckLine(ALIO)).toBe(""); // 연구기간 끝 연도로 맞춘 것에는 없다
    expect(alioCheckLine(null)).toBe("");
  });
});
