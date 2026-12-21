/** 특허 문서 화면 (ADR 0104) — 순수 규칙, 메뉴 등록, 과제 고르기(한 번만 요청), 세 문서 화면(맨 위 "변리사 검토용 초안",
 *  선행 특허 표·검색식, 발명자·기여도 빈칸, 부호·용어 점검 목록·[다시 점검]·저장 전 안내), 치는 동안 저장하지 않음.
 *  자료는 모두 지어낸 것이다. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, menuView } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import { feature as projectsFeature } from "@/features/projects/feature";
import type { ProjectRef } from "@/app/feature";
import type { PatentDoc } from "./api";
import { feature } from "./feature";
import { isSign, REVIEW_BANNER, sourcesOf, specDraft, specProblem, textToLines } from "./model";

const PID = "p-aaaaaaaaaaaa";
const PRIOR_ID = "d-aaaaaaaaaaa1";
const DISC_ID = "d-aaaaaaaaaaa2";
const SPEC_ID = "d-aaaaaaaaaaa3";
const SOURCE = { origin: "run" as const, label: "제안서", title: "선로 배수 막힘 영상 감지" };
const AI = { ok: true, called: true, notice: null };
const CHAIN = { prior_art: PRIOR_ID, invention_disclosure: null, patent_spec: null };
const base = (kind: PatentDoc["kind"], id: string, step: 1 | 2 | 3): Omit<PatentDoc, "prior_art" | "disclosure" | "spec"> => ({
  doc_id: id,
  kind,
  kind_label: { prior_art: "선행기술 조사서", invention_disclosure: "직무발명 신고서 초안", patent_spec: "특허 명세서·청구항 초안" }[kind],
  step,
  version: 1,
  title: "문서",
  project_id: PID,
  updated_at: "2026-12-21T00:00:00+00:00",
  shared: false,
  editable: true,
  banner: REVIEW_BANNER,
  next_kind: kind === "prior_art" ? "invention_disclosure" : kind === "invention_disclosure" ? "patent_spec" : null,
  next_label: kind === "prior_art" ? "직무발명 신고서 초안" : kind === "invention_disclosure" ? "특허 명세서·청구항 초안" : null,
  chain: CHAIN,
});
const PRIOR: PatentDoc = {
  ...base("prior_art", PRIOR_ID, 1),
  prior_art: {
    source: SOURCE,
    summary: ["조사 대상 기술은 선로 배수 막힘 영상 감지이다."],
    search: { searched_at: "2026-12-21 09:00", query_text: "선로 배수 막힘 영상 감지", keywords: ["배수 막힘 감지"], found: 1, live_label: "실시간 검색을 함께 했습니다.", live: [] },
    patents: [
      {
        ref: "aaaa1111bbbb2222",
        no: 1,
        number: "10-2099-0000001",
        title: "배수 상태 감지 장치",
        applicant: "가상기술 주식회사",
        gist: "배수로의 수위를 센서로 감지한다.",
        year: 2025,
        source_label: "KIPRIS 국내 특허",
        url: null,
        common: "두 기술 모두 배수 상태를 감지한다.",
        difference: "과제는 카메라 영상을 분석한다.",
        no_comparison: false,
      },
    ],
    notices: ["요청한 시점(2026-12-21 09:00)에 찾은 특허로 만든 초안입니다."],
    dropped: 1,
    dropped_notice: "근거를 확인하지 못한 AI 문장 1개를 뺐습니다",
    ai: AI,
  },
};
const DISC: PatentDoc = {
  ...base("invention_disclosure", DISC_ID, 2),
  chain: { ...CHAIN, invention_disclosure: DISC_ID },
  disclosure: {
    source: SOURCE,
    form_note: "사내 직무발명 신고서 양식 원본이 없어 일반적인 직무발명 신고 항목으로 정리했습니다. 사내 양식과 항목이 다를 수 있습니다.",
    blank_note: "발명자·기여도는 앱이 채우지 않습니다 — 직접 적어 주십시오.",
    items: [
      { key: "invention_title", title: "발명의 명칭", kind: "text", who: "ai", group: "발명의 내용", editable: true, value: "배수 막힘 영상 감지 장치", hint: null },
      { key: "effects", title: "발명의 효과", kind: "paragraphs", who: "ai", group: "발명의 내용", editable: true, value: [], hint: "근거가 확인된 내용이 없어 비워 두었습니다 — 직접 적어 주십시오." },
      { key: "prior_art", title: "선행기술 조사 결과", kind: "paragraphs", who: "app", group: "관련 정보", editable: false, value: ["「배수 상태 감지 장치」 가상기술 주식회사"], hint: null },
      { key: "inventors", title: "발명자", kind: "blank", who: "blank", group: "발명자", editable: false, value: "", hint: "발명자 성명·소속은 직접 적어 주십시오(앱이 채우지 않습니다)." },
      { key: "contribution", title: "기여도", kind: "blank", who: "blank", group: "발명자", editable: false, value: "", hint: "발명자별 기여도는 직접 적어 주십시오(앱이 채우지 않습니다)." },
    ],
    dropped: 0,
    dropped_notice: null,
    ai: AI,
  },
};
const CHECK = {
  ok: false,
  total: 1,
  counts: [
    { code: "sign_names", label: "같은 부호에 다른 이름", count: 1 },
    { code: "unused_sign", label: "쓰이지 않는 부호", count: 0 },
  ],
  issues: [{ code: "sign_names", label: "같은 부호에 다른 이름", message: "부호 120 에 이름이 여러 개입니다: 분석부, 판단부", sign: "120", name: "", values: ["분석부", "판단부"], where: ["구체적인 내용"] }],
  checked_at: "2026-12-21 09:05",
};
const SPEC: PatentDoc = {
  ...base("patent_spec", SPEC_ID, 3),
  chain: { prior_art: PRIOR_ID, invention_disclosure: DISC_ID, patent_spec: SPEC_ID },
  spec: {
    source: SOURCE,
    drawings_note: "도면은 직접 그려 주십시오 — 앱은 도면을 만들지 않습니다.",
    sections: [
      { key: "solution", title: "과제의 해결 수단", lines: ["감지 장치(100)는 분석부(120)를 포함한다."] },
      { key: "embodiment", title: "발명을 실시하기 위한 구체적인 내용", lines: ["판단부(120)는 막힘을 판단한다."] },
    ],
    reference_signs: [
      { sign: "100", name: "감지 장치" },
      { sign: "120", name: "분석부" },
    ],
    claims: [{ n: 1, kind: "independent", refers: null, text: "분석부(120)를 포함하는 감지 장치.", line: "【청구항 1】 분석부(120)를 포함하는 감지 장치." }],
    independent: 1,
    check: CHECK,
    dropped: 0,
    dropped_notice: null,
    ai: AI,
  },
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
const PROJECT: { project: ProjectRef; stages: [] } = {
  project: {
    id: PID,
    title: "배수 과제",
    documents: [
      { doc_id: "r-run1", kind: "proposal", source: "run", title: "선로 배수 막힘 영상 감지", updated_at: "2026-12-20T00:00:00Z" },
      { doc_id: "d-plan00000001", kind: "research_plan", source: "doc", title: "배수 계획", updated_at: "2026-12-21T00:00:00Z" },
    ],
  },
  stages: [],
};
function open(route: string, routes: Routes_ = {}) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features: { projects: true, patents: true } },
    "/v1/patents": { docs: [], banner: REVIEW_BANNER },
    "/v1/projects": { projects: [PROJECT.project], stages: [] },
    [`/v1/projects/${PID}`]: PROJECT,
    [`/v1/patents/${PRIOR_ID}`]: { patent: PRIOR },
    [`/v1/patents/${DISC_ID}`]: { patent: DISC },
    [`/v1/patents/${SPEC_ID}`]: { patent: SPEC },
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
  it("과제 폴더의 조사 대상·줄 나눔·부호 꼴", () => {
    expect(sourcesOf(PROJECT.project).map((s) => [s.origin, s.id])).toEqual([
      ["plan", "d-plan00000001"],
      ["run", "r-run1"],
    ]);
    expect(sourcesOf({ id: PID, documents: [{ doc_id: "d-x", kind: "trend_report" }] })).toEqual([]);
    expect(textToLines(" 가 \n\n 나 ")).toEqual(["가", "나"]);
    for (const s of ["10", "10a", "100-1", "10'"]) expect(isSign(s)).toBe(true);
    for (const s of ["", "십", "12345", "10ab"]) expect(isSign(s)).toBe(false);
  });

  it("저장 전 안내 — 부호 꼴·첫 청구항 독립항·종속항 인용", () => {
    const ind = { kind: "independent" as const, refers: "", text: "가" };
    expect(specProblem([{ sign: "가", name: "x" }], [ind])).toMatch("부호는");
    expect(specProblem([], [{ kind: "dependent", refers: "1", text: "가" }])).toMatch("독립항");
    expect(specProblem([], [ind, { kind: "dependent", refers: "2", text: "나" }])).toMatch("청구항 2번을 확인해 주십시오");
    // 숫자 뒤 조사는 숫자 읽기에 맞지 않을 수 있어 "n번을" 꼴로만 쓴다
    expect(specProblem([], [ind, { kind: "dependent", refers: "2", text: "나" }])).not.toMatch(/\d(을|를|이|가)\s/);
    expect(specProblem([{ sign: "", name: "" }], [ind, { kind: "dependent", refers: "1", text: "나" }])).toBeNull();
    expect(specDraft({ solution: "가\n나" }, [{ sign: " 10 ", name: "본체" }, { sign: "", name: "" }], [ind])).toEqual({
      sections: { solution: ["가", "나"] },
      reference_signs: [{ sign: "10", name: "본체" }],
      claims: [{ kind: "independent", refers: null, text: "가" }],
    });
  });
});

describe("메뉴 등록", () => {
  it("연구작업실 묶음의 '특허 문서' — 로그인한 누구나, 서버가 끄면 숨김, 문서 종류 셋·과제 폴더 동작", () => {
    for (const role of ["guest", "staff", "admin"]) {
      const view = menuView(REG, { role });
      const work = view.groups.find((g) => g.label === "연구작업실");
      expect(work?.items.find((i) => i.label === "특허 문서")?.to).toBe("/patents");
    }
    const off = menuView(REG, { role: "staff", features: { patents: false } });
    expect(off.groups.flatMap((g) => g.items).some((i) => i.label === "특허 문서")).toBe(false);
    expect(feature.docKinds?.map((k) => k.open({ doc_id: "d-x", kind: k.kind }))).toEqual(["/patents/d-x", "/patents/d-x", "/patents/d-x"]);
    const action = feature.projectActions![0]!;
    expect(action.to({ id: PID })).toBe(`/patents?project=${PID}`);
    expect(action.when?.(PROJECT.project)).toBe(true);
    expect(action.when?.({ id: PID, documents: [] })).toBe(false);
    expect(REG.routes.filter((r) => r.featureId === "patents").every((r) => r.auth === "login")).toBe(true);
  });
});

describe("특허 문서 목록 (/patents)", () => {
  it("맨 위 표시 → 과제·문서 고르기는 요청 없음 → [선행기술 조사 시작] 한 번 → 조사서 화면 (axe 0)", async () => {
    const { calls, container } = open(`/patents?project=${PID}`, {
      "/v1/patents/ai/prior-art": { patent: PRIOR },
    });
    expect(await screen.findByRole("heading", { level: 1, name: "특허 문서" })).toBeInTheDocument();
    expect(screen.getAllByTestId("review-banner")[0]).toHaveTextContent(REVIEW_BANNER);
    const doc = await screen.findByLabelText("조사할 문서");
    await userEvent.selectOptions(doc, "run:r-run1");
    expect(calls.filter((c) => c.url.includes("/ai/"))).toHaveLength(0);
    await expectNoA11yViolations(container);
    await userEvent.click(screen.getByRole("button", { name: "선행기술 조사 시작" }));
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 막힘 영상 감지" })).toBeInTheDocument();
    const posts = calls.filter((c) => c.url === "/v1/patents/ai/prior-art");
    expect(posts).toHaveLength(1);
    expect(JSON.parse(String(posts[0]?.init?.body))).toEqual({ run_id: "r-run1", project_id: PID });
  });
});

describe("문서 화면 (/patents/:id)", () => {
  it("조사서 — 첫 줄 표시·선행 특허 표·검색식, 치는 동안 저장하지 않고 [저장] 한 번 (axe 0)", async () => {
    let saved = false;
    const after: PatentDoc = { ...PRIOR, version: 2, prior_art: { ...PRIOR.prior_art!, summary: ["조사 대상 기술은 선로 배수 막힘 영상 감지이다. 덧붙임"] } };
    const { calls, container } = open(`/patents/${PRIOR_ID}`, {
      [`/v1/docs/${PRIOR_ID}`]: () => ((saved = true), { saved: true }),
      [`/v1/patents/${PRIOR_ID}`]: () => ({ patent: saved ? after : PRIOR }),
    });
    expect(await screen.findByRole("heading", { level: 1, name: "선로 배수 막힘 영상 감지" })).toBeInTheDocument();
    const main = container.querySelector("div")!;
    expect(within(main).getAllByTestId("review-banner")[0]).toHaveTextContent(REVIEW_BANNER);
    const table = screen.getByRole("list", { name: "선행 특허 표" });
    expect(within(table).getByText("10-2099-0000001")).toBeInTheDocument();
    expect(within(table).getByText("가상기술 주식회사")).toBeInTheDocument();
    expect(screen.getByTestId("prior-art-queries")).toHaveTextContent("배수 막힘 감지");
    expect(screen.getByRole("navigation", { name: "특허 문서 단계" })).toHaveTextContent("1. 선행기술 조사서");
    await expectNoA11yViolations(container);
    const summary = screen.getByLabelText("요약 (한 줄에 한 문장)");
    await userEvent.type(summary, " 덧붙임");
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByText("저장했습니다")).toBeInTheDocument();
    const puts = calls.filter((c) => c.init?.method === "PUT");
    expect(puts).toHaveLength(1);
    const body = JSON.parse(String(puts[0]?.init?.body));
    expect(body.base_version).toBe(1);
    expect(body.content.summary).toEqual(["조사 대상 기술은 선로 배수 막힘 영상 감지이다. 덧붙임"]);
    expect(body.content.comparisons[0].ref).toBe("aaaa1111bbbb2222");
    expect(screen.getByRole("button", { name: "직무발명 신고서 초안 만들기" })).toBeInTheDocument();
  });

  it("신고서 — 발명자·기여도는 고칠 칸이 없는 빈칸, 양식 원본 안내, 앱이 채운 칸 (axe 0)", async () => {
    const { container } = open(`/patents/${DISC_ID}`);
    expect(await screen.findByTestId("form-note")).toHaveTextContent("양식 원본이 없어");
    expect(screen.getByTestId("disclosure-blank-inventors")).toHaveTextContent("(빈칸)");
    expect(screen.getByTestId("disclosure-blank-contribution")).toHaveTextContent("(빈칸)");
    expect(screen.queryByRole("textbox", { name: "발명자" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "기여도" })).toBeNull();
    expect(screen.getByLabelText("발명의 명칭")).toHaveValue("배수 막힘 영상 감지 장치");
    expect(screen.getByTestId("disclosure-app-prior_art")).toHaveTextContent("배수 상태 감지 장치");
    expect(screen.getByText("근거가 확인된 내용이 없어 비워 두었습니다 — 직접 적어 주십시오.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
    await expectNoA11yViolations(container);
  });

  it("명세서 — 점검 목록, [다시 점검]은 고치는 중인 글을 보낸다(저장 없음), 잘못된 부호면 저장이 잠긴다 (axe 0)", async () => {
    const { calls, container } = open(`/patents/${SPEC_ID}`, {
      [`/v1/patents/${SPEC_ID}/check`]: { check: { ...CHECK, ok: true, total: 0, issues: [], checked_at: "" } },
    });
    const panel = await screen.findByTestId("term-check");
    expect(within(panel).getByText("부호 120 에 이름이 여러 개입니다: 분석부, 판단부")).toBeInTheDocument();
    expect(screen.getByTestId("drawings-note")).toHaveTextContent("도면은 직접 그려 주십시오");
    await expectNoA11yViolations(container);
    const embodiment = screen.getByLabelText("발명을 실시하기 위한 구체적인 내용");
    await userEvent.clear(embodiment);
    await userEvent.type(embodiment, "분석부(120)는 막힘을 판단한다.");
    expect(calls.filter((c) => c.init?.method === "PUT" || c.url.endsWith("/check"))).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "다시 점검" }));
    expect(await within(screen.getByTestId("term-check")).findByText("점검에서 찾은 문제가 없습니다.")).toBeInTheDocument();
    const check = calls.find((c) => c.url.endsWith("/check"));
    expect(JSON.parse(String(check?.init?.body)).sections.embodiment).toEqual(["분석부(120)는 막힘을 판단한다."]);
    expect(calls.filter((c) => c.init?.method === "PUT")).toHaveLength(0);
    await userEvent.clear(screen.getByLabelText("부호", { selector: "#sign-0" }));
    await userEvent.type(screen.getByLabelText("부호", { selector: "#sign-0" }), "백");
    expect(screen.getByRole("alert")).toHaveTextContent("부호는");
    expect(screen.getByRole("button", { name: "저장" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /만들기/ })).toBeNull(); // 마지막 단계 — 다음 문서 없음
  });
});
