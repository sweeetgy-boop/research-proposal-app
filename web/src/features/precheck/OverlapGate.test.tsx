/** 겹치는 기존 과제 확인(2026-12-14) — ② 에서 어떤 과제와 겹치는지 보이고 확인을 받은 뒤에만 다음 단계로.
 *  과제안을 골라 입력이 바뀐 뒤 서버가 막을 과제(표에 없던 과제)도 [다음] 때 물어 보여 준다. 확인은 단계 이동·새로 고침에도 남고,
 *  ③ 의 생성 요청에 실린다. 그래도 409(code=overlap_unconfirmed)면 내부 문구 대신 안내 + [유사과제 확인 단계로]. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { mockFetch, renderWithProviders } from "@/test/utils";
import { clearSession } from "@/auth/session";
import { getIdea, resetIdea, updateIdea } from "@/features/idea/store";
import { setPolicyChoice } from "@/features/policy/store";
import { emptyRequest } from "@/lib/validation";
import Precheck from "@/routes/Precheck";
import Clarify from "@/routes/Clarify";
import { ProblemBanner } from "@/components/ProblemBanner";
import { ApiError } from "@/api/client";
import type { ClarifyOutV2, PrecheckAlert, PrecheckFlowOut, PrecheckOut } from "@/api/types";
import { OVERLAP_UNCONFIRMED, ackCovers, ackState, gateSignature, isOverlapUnconfirmed, overlapRows } from "./model";

afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
  resetIdea();
  setPolicyChoice(null);
});

const alert = (over: Partial<PrecheckAlert>): PrecheckAlert => ({
  doc_id: "own:1",
  title: "궤도 상태 자동 감지 연구",
  tier: "own",
  similarity: 0.86,
  blocking: false,
  basis: "summary",
  keywords: ["궤도"],
  status: null,
  own_detail: "institute",
  tier_label: "사내(철도연구원)",
  rerank_score: 0.6,
  judgment: "partial",
  judgment_label: "일부 겹침",
  judgment_reason: "대상은 같으나 방법이 다름",
  judged_by: "argon",
  merged_ids: [],
  ...over,
});
const TABLE_ROW = alert({ doc_id: "own:1" }); // AI 판정 뒤 차단 아님
const NEW_ROW = alert({ doc_id: "alio:new", title: "표에 없던 기존 과제", blocking: true, tier_label: "사내(철도연구원)" });
const request = { ...emptyRequest(), current_state: "a", root_cause: "b", limitation: "c", goal: "원래 목표", title_hint: "원래 가제" };
const PRE = {
  notice: "",
  blocking: false,
  alerts: [TABLE_ROW],
  judgment: { status: "ai", judged_by: "argon", judged_by_label: "Argon", message: "", retry_available: false, candidates: 1, provider: "gemini", model: "argon", calls: 1 },
  core_keywords: ["궤도"],
  recommendations: { id: "rec-1", skipped_reason: null, no_recommendation_reason: null, provider: "gemini", model: "argon", fallback_local: false, transfer: { public_doc_ids: [], internal_doc_ids: [], excluded_doc_ids: [], calls: 1 }, regenerated: false, recommendations: [], discarded: [] },
} as unknown as PrecheckFlowOut;
const gateReply = (rows: PrecheckAlert[]) => ({ notice: "", alerts: rows, blocking: rows.some((r) => r.blocking), released: false, released_note: null, gate_reason: null, similar_count: 0 });
const COMPARISON = { notice: "", comparison: { aspects: [], proposal: null, projects: [], empty_reason: "유사한 과제를 고르면 비교표가 만들어집니다" } };

describe("확인이 필요한 과제 규칙", () => {
  it("표의 차단 행([관련 없음] 제외) + 서버 확인 행, 같은 문서는 한 번", () => {
    const blocked = alert({ doc_id: "a", blocking: true, merged_ids: ["a2"] });
    const rows = overlapRows([blocked, TABLE_ROW], {}, [alert({ doc_id: "a2", blocking: true }), NEW_ROW, alert({ doc_id: "x", blocking: false })]);
    expect(rows.map((r) => r.doc_id)).toEqual(["a", "alio:new"]);
    expect(overlapRows([blocked], { a: "unrelated" }, [alert({ doc_id: "a", blocking: true })])).toEqual([]); // 표에서 [관련 없음]
    expect(overlapRows([TABLE_ROW], {}, null)).toEqual([]);
  });

  it("확인은 지금 필요한 과제를 모두 덮을 때만 — 새 과제가 끼면 다시 받는다", () => {
    expect(ackCovers(["alio:new"], [NEW_ROW])).toBe(true);
    expect(ackCovers(["alio:new"], [NEW_ROW, alert({ doc_id: "b", blocking: true })])).toBe(false);
    expect(ackCovers(["a2"], [alert({ doc_id: "a", blocking: true, merged_ids: ["a2"] })])).toBe(true); // 묶음 구성원
    const base = { precheck: PRE, similarChoices: {}, request };
    const sig = gateSignature(request);
    expect(ackState({ ...base, gateAlerts: null, ackIds: ["old"] })).toEqual({ rows: [], ok: true, send: false }); // 옛 확인은 실리지 않는다
    expect(ackState({ ...base, gateAlerts: [NEW_ROW], gateSig: sig, ackIds: [] })).toMatchObject({ ok: false, send: false });
    expect(ackState({ ...base, gateAlerts: [NEW_ROW], gateSig: sig, ackIds: ["alio:new"] })).toMatchObject({ ok: true, send: true });
    // 서버 확인은 그 입력의 것일 때만 — 입력(과제명·목표)이 바뀌면 쓰지 않고, 같은 입력으로 돌아오면 다시 쓴다
    const changed = { ...base, request: { ...request, goal: "다른 목표" } };
    expect(ackState({ ...changed, gateAlerts: [NEW_ROW], gateSig: sig, ackIds: ["alio:new"] })).toEqual({ rows: [], ok: true, send: false });
    expect(gateSignature({ ...request, title_hint: "" }, "간편 가제")).toBe(gateSignature({ ...request, title_hint: "간편 가제" }));
  });
});

describe("② [다음] — 서버에 물어 겹치는 과제를 보이고 확인을 받는다", () => {
  it("입력이 바뀌어 표에 없던 과제가 걸리면: 제목을 보이고 멈춤 → 확인란 표시 → 다음 단계로, 확인이 상태에 남는다", async () => {
    const { calls } = mockFetch({ "/v1/precheck/comparison": COMPARISON, "/v1/precheck/choices": gateReply([NEW_ROW, TABLE_ROW]) });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request });
    renderWithProviders(<Precheck />, { route: "/new/precheck" });
    const next = screen.getByRole("button", { name: /다음: 선행연구 브리핑/ });
    expect(next).toBeEnabled(); // 표만 보면 겹치는 과제가 없다
    expect(screen.queryByTestId("overlap-gate")).toBeNull();
    await userEvent.click(next);
    const box = await screen.findByTestId("overlap-gate");
    expect(within(box).getByText("표에 없던 기존 과제")).toBeInTheDocument(); // 어떤 과제와 겹치는지
    expect(within(box).getByRole("alert")).toHaveTextContent("겹치는 기존 과제가 있습니다");
    expect(getIdea().gateAlerts?.map((a) => a.doc_id)).toEqual(["alio:new"]);
    expect(next).toBeDisabled();
    expect(screen.getByText(/겹치는 기존 과제를 확인해 주세요/)).toBeInTheDocument();
    const sent = JSON.parse(String(calls.find((c) => c.url === "/v1/precheck/choices")!.init!.body));
    expect(sent.goal).toBe("원래 목표"); // 다음 단계로 가져갈 입력 그대로 묻는다
    await userEvent.click(within(box).getByLabelText(/겹치는 과제를 확인했고, 차별화해서 진행합니다/));
    expect(getIdea().ackIds).toEqual(["alio:new"]);
    expect(next).toBeEnabled();
    await userEvent.click(next);
    await waitFor(() => expect(getIdea().acknowledged).toBe(true));
    expect(ackState(getIdea())).toMatchObject({ ok: true, send: true });
    // 새로 고침(sessionStorage 에서 다시 읽음)에도 확인이 남는다
    const stored = JSON.parse(sessionStorage.getItem("rra-idea")!);
    expect(stored.ackIds).toEqual(["alio:new"]);
    expect(stored.gateAlerts[0].doc_id).toBe("alio:new");
    expect(stored.gateSig).toBe(gateSignature(request));
    // 확인 뒤에는 경고가 아니라 확인 완료 상태
    expect(within(screen.getByTestId("overlap-gate")).getByRole("status")).toHaveTextContent("확인했습니다");
  });

  it("겹치는 과제가 없으면 확인 절차 없이 바로 넘어간다", async () => {
    mockFetch({ "/v1/precheck/comparison": COMPARISON, "/v1/precheck/choices": gateReply([TABLE_ROW]) });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request });
    renderWithProviders(<Precheck />, { route: "/new/precheck" });
    await userEvent.click(screen.getByRole("button", { name: /다음: 선행연구 브리핑/ }));
    await waitFor(() => expect(getIdea().gateAlerts).toEqual([]));
    expect(screen.queryByTestId("overlap-gate")).toBeNull();
    expect(getIdea().acknowledged).toBe(false);
    expect(ackState(getIdea())).toEqual({ rows: [], ok: true, send: false });
  });

  it("이미 확인한 과제면 다시 묻지 않는다 (이전 단계로 갔다 와도 유지)", async () => {
    mockFetch({ "/v1/precheck/comparison": COMPARISON, "/v1/precheck/choices": gateReply([NEW_ROW]) });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request, gateAlerts: [NEW_ROW], gateSig: gateSignature(request), ackIds: ["alio:new"], acknowledged: true });
    renderWithProviders(<Precheck />, { route: "/new/precheck" });
    // ② 로 돌아오면 확인한 과제 상자가 "확인 완료" 상태로 계속 보인다 (사라지지 않는다)
    const box = screen.getByTestId("overlap-gate");
    expect(within(box).getByRole("checkbox")).toBeChecked();
    expect(within(box).getByRole("status")).toHaveTextContent("겹치는 기존 과제 1건 — 확인했습니다");
    expect(within(box).getByText("표에 없던 기존 과제")).toBeInTheDocument();
    expect(within(box).queryByRole("alert")).toBeNull();
    const next = screen.getByRole("button", { name: /다음: 선행연구 브리핑/ });
    expect(next).toBeEnabled();
    await userEvent.click(next);
    await waitFor(() => expect(getIdea().acknowledged).toBe(true));
    expect(screen.queryByText(/확인란에 표시해 주세요/)).toBeNull();
  });
});

describe("③ 생성 요청 — 확인 값이 실리고, 409 는 안내 + 버튼", () => {
  const clarify: ClarifyOutV2 = {
    questions: [{ id: "q1", topic: "target", topic_label: "대상", question: "대상 노선은 어디입니까?", hint: null }],
    skip_allowed: true,
    status: "ok",
    status_label: "",
    reason: null,
    reason_label: null,
    source: "argon",
    policy_needed: false,
  } as unknown as ClarifyOutV2;
  const conflict = () =>
    new Response(JSON.stringify({ type: "about:blank", title: "확인 필요", status: 409, detail: OVERLAP_UNCONFIRMED, code: "overlap_unconfirmed" }), {
      status: 409,
      headers: { "content-type": "application/problem+json" },
    });

  it("② 에서 확인했으면 acknowledged=true 로 생성을 요청한다", async () => {
    const { calls } = mockFetch({ "/v1/precheck/clarify": clarify, "/v1/runs": { run_id: "20260101000000-aaaaaaaa", status: "queued" } });
    updateIdea({ precheck: { ...PRE, blocking: true } as unknown as PrecheckOut, request: { ...request, policy_basis: "근거" }, gateAlerts: [NEW_ROW], gateSig: gateSignature(request), ackIds: ["alio:new"], acknowledged: true });
    renderWithProviders(<Clarify />);
    await userEvent.click(await screen.findByRole("button", { name: "건너뛰고 생성" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/v1/runs")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.url === "/v1/runs")!.init!.body)).acknowledged).toBe(true);
  });

  it("409 면 내부 문구 대신 안내와 [유사과제 확인 단계로] — 적은 답은 남는다", async () => {
    const { calls } = mockFetch({ "/v1/precheck/clarify": clarify, "/v1/runs": conflict });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request: { ...request, policy_basis: "근거" } });
    renderWithProviders(<Clarify />);
    await userEvent.type(await screen.findByLabelText(/대상 노선은 어디입니까/), "경부선");
    await userEvent.click(screen.getByRole("button", { name: "답하고 생성 시작" }));
    const box = await screen.findByTestId("overlap-unconfirmed");
    expect(box).toHaveTextContent("겹치는 기존 과제가 있습니다. 유사과제 확인 단계에서 확인해 주세요.");
    expect(box).not.toHaveTextContent(/409|acknowledged|상태 충돌/);
    expect(within(box).getByRole("button", { name: "유사과제 확인 단계로" })).toBeInTheDocument();
    expect(JSON.parse(String(calls.find((c) => c.url === "/v1/runs")!.init!.body)).acknowledged).toBe(false);
    // 답은 화면 상태에 남는다 — ② 를 다녀와도, 새로 고쳐도
    expect(screen.getByLabelText(/대상 노선은 어디입니까/)).toHaveValue("경부선");
    expect(getIdea().clarifyDraft).toEqual({ "대상 노선은 어디입니까?": "경부선" });
    expect(JSON.parse(sessionStorage.getItem("rra-idea")!).clarifyDraft["대상 노선은 어디입니까?"]).toBe("경부선");
  });
});

describe("오류 안내 — 상태 번호·내부 말 없이", () => {
  it("머리말은 상태별 한국어, 번호는 보이지 않는다", () => {
    const err = new ApiError({ type: "about:blank", title: "상태 충돌", status: 409, detail: "그림 준비 중 — 끝나면 진행할 수 있습니다." });
    renderWithProviders(<ProblemBanner error={err} />);
    const banner = screen.getByRole("alert");
    expect(banner).toHaveTextContent("지금은 진행할 수 없습니다");
    expect(banner).toHaveTextContent("그림 준비 중 — 끝나면 진행할 수 있습니다.");
    expect(banner).not.toHaveTextContent(/409|상태 충돌/);
    expect(isOverlapUnconfirmed(err)).toBe(false);
  });
});

describe("추천 과제안 사전 판정 (ADR 0076)", () => {
  const card = (over: Record<string, unknown> = {}) => ({
    index: 0,
    title: "진행 속도 추정 과제",
    summary: "요약",
    goal: "구간별 진행 속도 추정",
    method: "검측 이력 분석",
    scope: "일반철도",
    differentiation: "기존 과제는 감지에 그침",
    reasons: [],
    build_on: "",
    risks: "",
    compared_with: [],
    evidence: [],
    overlap_warning: [],
    ...over,
  });
  const recs = (cards: unknown[], reason: string | null = null) =>
    ({ id: "rec-1", skipped_reason: null, no_recommendation_reason: reason, provider: "gemini", model: "argon", fallback_local: false, transfer: { public_doc_ids: [], internal_doc_ids: [], excluded_doc_ids: [], calls: 1 }, regenerated: false, recommendations: cards, discarded: [] });

  it("고르면 확인이 필요한 안은 카드에 '기존 과제와 일부 겹침: 「…」' 을 보인다 — 겹치지 않는 안에는 없다", () => {
    mockFetch({ "/v1/precheck/comparison": COMPARISON });
    const pre = { ...PRE, recommendations: recs([card({ gate_titles: ["역사 시설 관리 기준 연구 (가짜)"] }), card({ index: 1, title: "다른 과제", gate_titles: [] })]) };
    updateIdea({ precheck: pre as unknown as PrecheckOut, request });
    renderWithProviders(<Precheck />, { route: "/new/precheck" });
    const cards = screen.getAllByTestId("plan-card");
    const mark = within(cards[0]!).getByTestId("gate-overlap");
    expect(mark).toHaveTextContent("기존 과제와 일부 겹침: 「역사 시설 관리 기준 연구 (가짜)」");
    expect(mark).toHaveTextContent("이 안으로 진행하면 다음 단계로 넘어갈 때 겹치는 과제를 확인해야 합니다.");
    expect(within(cards[1]!).queryByTestId("gate-overlap")).toBeNull();
  });

  it("남는 안이 없으면 억지로 채우지 않고 '추천할 과제 없음' 과 사유를 보인다", () => {
    mockFetch({ "/v1/precheck/comparison": COMPARISON });
    const reason = "추천할 과제 없음 — 만든 과제안 2건이 모두 기존 과제와 겹쳐 뺐습니다.";
    updateIdea({ precheck: { ...PRE, recommendations: recs([], reason) } as unknown as PrecheckOut, request });
    renderWithProviders(<Precheck />, { route: "/new/precheck" });
    expect(screen.getAllByText("추천할 과제 없음").length).toBeGreaterThan(0);
    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(screen.queryAllByTestId("plan-card")).toHaveLength(0);
  });
});

describe("③ 새로 고침 — 받은 질문과 적던 답이 남는다", () => {
  const clarify = {
    questions: [{ id: "q1", topic: "target", topic_label: "대상", question: "대상 노선은 어디입니까?", hint: null }],
    skip_allowed: true,
    status: "ok",
    status_label: "",
    reason: null,
    reason_label: null,
    source: "argon",
    policy_needed: false,
  } as unknown as ClarifyOutV2;

  it("같은 입력이면 저장해 둔 질문을 그대로 보이고 서버에 다시 묻지 않는다", async () => {
    const req = { ...request, policy_basis: "근거" };
    const first = mockFetch({ "/v1/precheck/clarify": clarify });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request: req });
    const view = renderWithProviders(<Clarify />);
    await userEvent.type(await screen.findByLabelText(/대상 노선은 어디입니까/), "경부선");
    expect(first.calls.filter((c) => c.url === "/v1/precheck/clarify")).toHaveLength(1);
    expect(getIdea().clarifyCache?.sig).toBe(JSON.stringify(req));
    view.unmount();
    vi.unstubAllGlobals();
    // 새로 고침: 새 화면(쿼리 캐시 없음)에서 다시 그린다 — 모델이 이번에는 다른 질문을 내더라도 묻지 않는다
    const second = mockFetch({ "/v1/precheck/clarify": { ...clarify, questions: [{ ...clarify.questions[0]!, question: "다른 질문입니까?" }] } });
    renderWithProviders(<Clarify />);
    expect(await screen.findByLabelText(/대상 노선은 어디입니까/)).toHaveValue("경부선");
    expect(second.calls.filter((c) => c.url === "/v1/precheck/clarify")).toHaveLength(0);
  });

  it("입력이 바뀌면 질문을 다시 받는다", async () => {
    const { calls } = mockFetch({ "/v1/precheck/clarify": clarify });
    updateIdea({ precheck: PRE as unknown as PrecheckOut, request: { ...request, policy_basis: "근거" }, clarifyCache: { sig: "다른 입력", data: clarify } });
    renderWithProviders(<Clarify />);
    await screen.findByLabelText(/대상 노선은 어디입니까/);
    expect(calls.filter((c) => c.url === "/v1/precheck/clarify")).toHaveLength(1);
  });
});
