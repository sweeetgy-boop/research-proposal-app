/** 예상 성과(안) 화면 (ADR 0097) — 갈래별 목록·나온 곳·비슷한 기존 건·차이점, "확인된 유사 건 없음", 근거 부족 안내,
 *  AI 실패 안내, 고르기(클릭만으로는 저장하지 않는다) → [고른 것 저장], 연구계획서 패널의 [기대효과·활용방안에 넣기]
 *  (고른 것 저장 → 넣기 순서), 화면에 내부 번호·점수 없음. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import type { OutcomesView } from "./api";
import { choiceChanged, ideaSignature, latest, latestPlanId, proposalRunId, toggle } from "./model";
import { OutcomesCard } from "./OutcomesCard";
import PlanPanel from "./PlanPanel";
import { feature } from "./feature";

const FACTS = { quote: "", department: "", target: "" };
const VIEW: OutcomesView = {
  doc_id: "d-000000000001",
  version: 1,
  title: "예상 성과(안) — 선로 배수 막힘 영상 감지",
  name: "예상 성과(안)",
  project_id: "p-1",
  updated_at: "2026-12-21T00:00:00Z",
  shared: false,
  editable: true,
  source: { origin: "run", label: "제안서", title: "선로 배수 막힘 영상 감지" },
  notice: "요청한 시점(2026-12-21 09:00)에 찾은 기존 특허·논문과 견준 예상 성과(안)입니다.",
  searched_at: "2026-12-21 09:00",
  search: {
    keywords: [],
    found: [
      { key: "patent", label: "특허", count: 1 },
      { key: "paper", label: "논문", count: 0 },
    ],
    live_label: "실시간 검색 없이 저장된 자료로 만들었습니다.",
    live: [],
  },
  branches: [
    {
      key: "patent",
      label: "특허",
      rule: "",
      failed: false,
      notice: null,
      candidates: [
        {
          id: "patent-1",
          title: "배수 막힘 영상 감지 장치",
          ...FACTS,
          basis: [{ key: "method", title: "연구 방법 및 주요내용" }],
          similar: [{ ref: "abc", title: "배수 상태 감지 장치", by: "가상기술", year: 2024, source_label: "KIPRIS 국내 특허", url: "https://example.org/p" }],
          no_similar: false,
          difference: "센서 방식과 달리 영상으로 감지한다.",
          chosen: false,
        },
        {
          id: "patent-2",
          title: "배수로 수위 경보 방법",
          ...FACTS,
          basis: [{ key: "objective", title: "연구목적" }],
          similar: [],
          no_similar: true,
          difference: "확인된 유사 건 없음",
          chosen: false,
        },
      ],
    },
    { key: "paper", label: "논문", rule: "", failed: false, notice: "추천할 예상 성과가 없습니다(근거 부족)", candidates: [] },
  ],
  chosen: [],
  others_notice: null,
  field: null,
  dropped: 1,
  dropped_notice: "근거를 확인하지 못했거나 이미 있는 내용이라 뺀 후보 1개 — 같은 내용의 기존 건이 이미 있음 1개",
  ai: { ok: true, called: true, notice: null },
  applied: [],
};

afterEach(() => vi.unstubAllGlobals());

describe("규칙", () => {
  it("고르기·바뀜·출처 찾기", () => {
    expect(toggle(["a"], "b")).toEqual(["a", "b"]);
    expect(toggle(["a", "b"], "a")).toEqual(["b"]);
    expect(choiceChanged(VIEW, null)).toBe(false);
    expect(choiceChanged({ ...VIEW, chosen: ["a", "b"] }, ["b", "a"])).toBe(false);
    expect(choiceChanged(VIEW, ["patent-1"])).toBe(true);
    const project = {
      id: "p-1",
      documents: [
        { doc_id: "r-1", kind: "proposal", source: "run" as const },
        { doc_id: "d-1", kind: "research_plan", updated_at: "2026-12-01" },
        { doc_id: "d-2", kind: "research_plan", updated_at: "2026-12-20" },
      ],
    };
    expect(proposalRunId(project)).toBe("r-1");
    expect(latestPlanId(project)).toBe("d-2");
    expect(latest([{ ...row, doc_id: "a", updated_at: "1" }, { ...row, doc_id: "b", updated_at: "2" }])?.doc_id).toBe("b");
    expect(ideaSignature({ goal: "가" })).toBe(ideaSignature({ goal: " 가 ", similar_choices: [1] }));
    expect(ideaSignature({ goal: "가" })).not.toBe(ideaSignature({ goal: "나" }));
  });

  it("기능 등록 — 서버 스위치 이름 outcomes, 네 자리(과제 폴더·②·연구계획서·⑥)", () => {
    expect(feature.id).toBe("outcomes");
    expect(feature.projectPanels?.map((p) => p.id)).toEqual(["outcomes"]);
    expect(feature.panels?.map((p) => p.slot)).toEqual(["precheck", "plan", "finalize"]);
    expect(feature.menu).toBeUndefined();
  });
});

const row = { doc_id: "x", title: "", version: 1, project_id: null as string | null, origin: "idea" as "idea" | "run" | "plan", source_title: "", updated_at: "", candidates: 0, chosen: 0 };

describe("예상 성과(안) 카드", () => {
  it("갈래별 목록·나온 곳·비슷한 기존 건·차이점, 유사 건 없음, 근거 부족, 내부 번호·점수 없음", async () => {
    const { container } = renderWithProviders(<OutcomesCard view={VIEW} hint="연구계획서 화면에서 넣습니다." />);
    const patents = screen.getByTestId("outcomes-patent");
    expect(within(patents).getByRole("heading")).toHaveTextContent("특허 — 예상 성과(안)");
    const rows = within(patents).getAllByTestId("outcome-row");
    expect(rows[0]).toHaveTextContent("특허 「배수 막힘 영상 감지 장치」");
    expect(rows[0]).toHaveTextContent("나온 곳: 연구 방법 및 주요내용");
    expect(rows[0]).toHaveTextContent("배수 상태 감지 장치");
    expect(rows[0]).toHaveTextContent("KIPRIS 국내 특허 · 가상기술 · 2024년");
    expect(rows[0]).toHaveTextContent("센서 방식과 달리 영상으로 감지한다.");
    expect(within(rows[1]!).getByTestId("no-similar")).toHaveTextContent("확인된 유사 건 없음");
    expect(screen.getByTestId("outcomes-paper")).toHaveTextContent("추천할 예상 성과가 없습니다(근거 부족)");
    expect(container.textContent).not.toMatch(/점수|확률|d-0000|patent-1|D1/);
    expect(screen.getByText("연구계획서 화면에서 넣습니다.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "기대효과·활용방안에 넣기" })).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("고르기는 클릭만으로 저장하지 않고 [고른 것 저장] 으로", async () => {
    const saved = { ...VIEW, version: 2, chosen: ["patent-2"] };
    const { calls } = mockFetch({ [`/v1/outcomes/${VIEW.doc_id}/choices`]: { outcomes: saved, saved: true } });
    renderWithProviders(<OutcomesCard view={VIEW} />);
    const save = screen.getByRole("button", { name: "고른 것 저장" });
    expect(save).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /「배수로 수위 경보 방법」/ }));
    expect(calls).toEqual([]);
    expect(screen.getByText("고른 것 1건")).toBeInTheDocument();
    await userEvent.click(save);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]!.init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({ base_version: 1, chosen: ["patent-2"] });
  });

  it("AI 실패면 사유를 보이고 고를 것이 없다", () => {
    const failed: OutcomesView = {
      ...VIEW,
      ai: { ok: false, called: true, notice: "AI가 예상 성과(안)를 만들지 못했습니다 — 사유: 응답 없음." },
      branches: VIEW.branches.map((b) => ({ ...b, notice: null, candidates: [] })),
    };
    renderWithProviders(<OutcomesCard view={failed} />);
    expect(screen.getByTestId("outcomes-ai-failed")).toHaveTextContent("만들지 못했습니다");
    expect(screen.queryByRole("button", { name: "고른 것 저장" })).toBeNull();
    expect(screen.queryByText(/추천할 예상 성과가 없습니다/)).toBeNull();
    expect(screen.queryByTestId("shared-none")).toBeNull(); // 공유받은 문서의 말이다
  });
});

describe("연구계획서 패널", () => {
  it("받은 것을 보이고, 고른 것 저장 → 기대효과·활용방안에 넣기", async () => {
    const chosen = { ...VIEW, version: 2, chosen: ["patent-1"] };
    const order: string[] = [];
    const { calls } = mockFetch({
      "/v1/outcomes": { docs: [{ ...row, doc_id: VIEW.doc_id, project_id: "p-1", origin: "run", updated_at: "2" }] },
      [`/v1/outcomes/${VIEW.doc_id}`]: { outcomes: VIEW },
      [`/v1/outcomes/${VIEW.doc_id}/choices`]: () => (order.push("choices"), { outcomes: chosen, saved: true }),
      [`/v1/outcomes/${VIEW.doc_id}/apply`]: () => (
        order.push("apply"), { outcomes: { ...chosen, version: 3 }, plan: { doc_id: "d-plan", version: 5, project_id: "p-1" }, added: 2 }
      ),
    });
    renderWithProviders(<PlanPanel planDocId="d-plan" planVersion={4} projectId="p-1" dirty={false} />);
    expect(await screen.findByText("특허 「배수 막힘 영상 감지 장치」")).toBeInTheDocument();
    const apply = screen.getByRole("button", { name: "기대효과·활용방안에 넣기" });
    expect(apply).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /「배수 막힘 영상 감지 장치」/ }));
    await userEvent.click(apply);
    await waitFor(() => expect(order).toEqual(["choices", "apply"]));
    const sent = calls.find((c) => c.url.endsWith("/apply"))!;
    expect(JSON.parse(String(sent.init?.body))).toEqual({ plan_doc_id: "d-plan", base_version: 4, again: false });
    // 패널은 계획서 칸 묶음(<form>) 안에 그려진다 — 단추는 제출 단추가 아니다
    for (const b of screen.getAllByRole("button")) expect(b).toHaveAttribute("type", "button");
  });
});

describe("전에 넣은 줄·공유받은 문서", () => {
  it("계획서에서 고친 줄은 다시 넣지 않고 알리며, 다시 넣기를 눌러야 넣는다", async () => {
    const chosen = { ...VIEW, chosen: ["patent-1"] };
    let held: string | null = "전에 넣은 성과인데 … 두 번 들어갑니다.";
    const { calls } = mockFetch({
      [`/v1/outcomes/${VIEW.doc_id}/apply`]: () => ({ outcomes: chosen, plan: { doc_id: "d-plan", version: 4, project_id: "p-1" }, added: held ? 0 : 2, held_notice: held }),
    });
    renderWithProviders(<OutcomesCard view={chosen} planTarget={{ planDocId: "d-plan", planVersion: 4 }} />);
    await userEvent.click(screen.getByRole("button", { name: "기대효과·활용방안에 넣기" }));
    expect(await screen.findByTestId("body-held")).toHaveTextContent("두 번 들어갑니다");
    expect(screen.queryByText("이미 넣은 내용입니다.")).toBeNull();
    held = null;
    await userEvent.click(screen.getByRole("button", { name: "그래도 다시 넣기" }));
    await waitFor(() => expect(screen.queryByTestId("body-held")).toBeNull());
    const sent = calls.filter((c) => c.url.endsWith("/apply")).map((c) => (JSON.parse(String(c.init?.body)) as { again: boolean }).again);
    expect(sent).toEqual([false, true]);
  });

  it("공유받은 문서 — 빠진 칸은 그리지 않고, 고른 것이 없으면 한 줄만", () => {
    const shared: OutcomesView = {
      ...VIEW,
      shared: true,
      editable: false,
      notice: "공유받은 예상 성과(안)입니다.",
      // 서버가 보내지 않는 칸 (ADR 0125)
      ...{ project_id: undefined, searched_at: undefined, search: undefined, dropped: undefined, dropped_notice: undefined, ai: undefined, field: undefined, applied: undefined },
    };
    const { rerender } = renderWithProviders(<OutcomesCard view={shared} />);
    expect(screen.getByText(/배수 막힘 영상 감지 장치/)).toBeInTheDocument();
    expect(screen.queryByText(/찾은 기존 건/)).toBeNull();
    expect(screen.queryByTestId("shared-none")).toBeNull();
    expect(screen.queryByRole("button", { name: /저장|넣기/ })).toBeNull();
    rerender(<OutcomesCard view={{ ...shared, branches: [], chosen: [] }} />);
    expect(screen.getByTestId("shared-none")).toHaveTextContent("고른 성과 없음");
  });
});

describe("연구계획서 패널 — 기본 선택·저장 안 한 고침", () => {
  it("다른 과제·② 단계 문서는 기본으로 고르지 않고, 사람이 고르면 출처 제목과 함께 보인다", async () => {
    const other: OutcomesView = { ...VIEW, doc_id: "d-000000000009", project_id: null, source: { origin: "idea", label: "유사과제 확인 단계의 입력", title: "다른 가제" } };
    const { calls } = mockFetch({
      "/v1/outcomes": { docs: [{ ...row, doc_id: other.doc_id, project_id: null, origin: "idea", source_title: "다른 가제", updated_at: "9" }] },
      [`/v1/outcomes/${other.doc_id}`]: { outcomes: other },
    });
    renderWithProviders(<PlanPanel planDocId="d-plan" planVersion={4} projectId="p-1" dirty={false} />);
    const select = await screen.findByLabelText("받은 예상 성과(안)");
    expect(select).toHaveValue("");
    expect(screen.queryByTestId("outcomes-card")).toBeNull();
    expect(calls.some((c) => c.url === `/v1/outcomes/${other.doc_id}`)).toBe(false);
    expect(select).toHaveTextContent("다른 곳 · 유사과제 확인 단계에서 받음 (다른 가제)");
    await userEvent.selectOptions(select, other.doc_id);
    expect(await screen.findByTestId("outcomes-card")).toHaveTextContent("유사과제 확인 단계의 입력에서 받음 (다른 가제)");
  });

  it("같은 과제에서 받은 것이 있으면 그것이 기본", async () => {
    mockFetch({
      "/v1/outcomes": {
        docs: [
          { ...row, doc_id: "d-000000000009", project_id: null, origin: "idea", updated_at: "9" },
          { ...row, doc_id: VIEW.doc_id, project_id: "p-1", origin: "run", updated_at: "1" },
        ],
      },
      [`/v1/outcomes/${VIEW.doc_id}`]: { outcomes: VIEW },
    });
    renderWithProviders(<PlanPanel planDocId="d-plan" planVersion={4} projectId="p-1" dirty={false} />);
    expect(await screen.findByLabelText("받은 예상 성과(안)")).toHaveValue(VIEW.doc_id);
    expect(await screen.findByTestId("outcomes-card")).toBeInTheDocument();
  });

  it("계획서에 저장 안 한 고침이 있으면 [넣기] 를 막고 먼저 저장하라고 알린다", async () => {
    const chosen = { ...VIEW, chosen: ["patent-1"] };
    const { calls } = mockFetch({
      "/v1/outcomes": { docs: [{ ...row, doc_id: VIEW.doc_id, project_id: "p-1", origin: "run", updated_at: "2" }] },
      [`/v1/outcomes/${VIEW.doc_id}`]: { outcomes: chosen },
    });
    renderWithProviders(<PlanPanel planDocId="d-plan" planVersion={4} projectId="p-1" dirty={true} />);
    const apply = await screen.findByRole("button", { name: "기대효과·활용방안에 넣기" });
    expect(apply).toBeDisabled();
    expect(screen.getByTestId("outcomes-save-plan-first")).toHaveTextContent("계획서를 먼저 저장해 주십시오");
    expect(calls.some((c) => c.url.endsWith("/apply"))).toBe(false);
  });
});
