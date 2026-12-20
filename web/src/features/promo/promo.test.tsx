/** 성과 홍보문 화면 (ADR 0106) — 순수 규칙, 메뉴 등록, 고르기(한 자씩 쳐도 찾지 않음 → [찾기], 갈래 고르기 → [초안 만들기] 한 번),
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
import type { Promo, PromoSourceRow } from "./api";
import { feature } from "./feature";
import { draftProblem, kindHasText, lengthProblem, linesOf, pressEdit, sourceMeta, videoEdit } from "./model";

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
  notice: "초안 — 홍보 담당 확인 전 배포하지 마십시오",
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
  it("연구정보실 묶음의 성과 홍보문 — 로그인한 누구나, 문서 종류, 완료 과제 폴더 동작", () => {
    for (const role of ["guest", "staff", "admin"]) {
      const info = menuView(REG, { role }).groups.find((g) => g.label === "연구정보실");
      expect(info?.items.map((i) => i.label)).toEqual(["성과 홍보문"]);
      expect(info?.items[0]?.to).toBe("/promo");
    }
    expect(menuView(REG, { role: "staff", features: { promo: false } }).groups.some((g) => g.label === "연구정보실")).toBe(false);
    expect(feature.docKinds?.[0]?.open({ doc_id: ID, kind: "promo" })).toBe(`/promo/${ID}`);
    const action = feature.projectActions?.[0];
    expect(action?.to({ id: "p-aaaaaaaaaaaa" })).toBe("/promo?project=p-aaaaaaaaaaaa");
    expect(action?.when?.({ id: "p-aaaaaaaaaaaa", stage: "done" })).toBe(true);
    expect(action?.when?.({ id: "p-aaaaaaaaaaaa", stage: "running" })).toBe(false);
    expect(REG.routes.filter((r) => r.featureId === "promo").every((r) => r.auth === "login")).toBe(true);
  });
});

describe("고르기 (/promo)", () => {
  it("한 자씩 쳐도 찾지 않고 [찾기] → 요약문 고르기 → 갈래 → [초안 만들기] 한 번 (axe 0, 내부 번호 없음)", async () => {
    const { calls, container } = open("/promo", {
      "/v1/promo/ai/draft": (init?: RequestInit) => (init?.method === "POST" ? { promo: PROMO } : problem(405, "")),
    });
    expect(await screen.findByRole("heading", { level: 1, name: "성과 홍보문" })).toBeInTheDocument();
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
    expect(JSON.parse(String(posts[0]?.init?.body))).toEqual({ source_ref: { doc_id: "alio:own-zzzz" }, kinds: ["press", "video"], project_id: null });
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
