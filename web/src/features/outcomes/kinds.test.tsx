/** 예상 성과(안)의 종류·과제 분야 화면 (ADR 0122) — 추천이 있는 종류만 펼침, 접힌 한 줄, 구절·부서·적용 대상,
 *  연구계획서에 아직 넣지 못하는 종류 안내, 분야는 제안으로만 → 눌러야 저장. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import type { OutcomeBranch, OutcomeCandidate, OutcomesField, OutcomesView } from "./api";
import { branchState, canApply, savedOnly } from "./model";
import { OutcomesCard } from "./OutcomesCard";

const row = (id: string, title: string, more: Partial<OutcomeCandidate> = {}): OutcomeCandidate => ({
  id,
  title,
  basis: [{ key: "method", title: "연구방법" }],
  quote: "배수 점검 절차를 정리하여",
  department: "",
  target: "",
  similar: [],
  no_similar: false,
  difference: "",
  chosen: false,
  ...more,
});
const kind = (key: string, label: string, candidates: OutcomeCandidate[], more: Partial<OutcomeBranch> = {}): OutcomeBranch => ({
  key,
  label,
  rule: "",
  failed: false,
  applies: false,
  notice: candidates.length ? null : "추천할 예상 성과가 없습니다(근거 부족)",
  candidates,
  ...more,
});
const FIELD: OutcomesField = {
  value: null,
  label: null,
  guess: { field: "technology", label: "기술", why: "과제 글의 낱말" },
  options: [
    { key: "management", label: "경영" },
    { key: "technology", label: "기술" },
  ],
};
const VIEW: OutcomesView = {
  doc_id: "d-000000000001",
  version: 1,
  title: "예상 성과(안) — 배수",
  name: "예상 성과(안)",
  project_id: "p-1",
  updated_at: "",
  shared: false,
  editable: true,
  source: { origin: "run", label: "제안서", title: "배수" },
  notice: "예상 성과(안)입니다.",
  searched_at: "",
  search: { keywords: [], found: [], live_label: "저장된 자료", live: [] },
  branches: [
    kind("patent", "특허", [row("patent-1", "배수 감지 장치", { no_similar: true, difference: "확인된 유사 건 없음" })], { applies: true }),
    kind("manual", "매뉴얼·지침", [row("manual-1", "배수 점검 매뉴얼", { department: "시설처", target: "선로 배수로" })], {
      rule: "지어낸 근거 조항",
    }),
    kind("regulation", "규정·업무기준 제·개정", [row("regulation-1", "배수 점검 기준")]),
    kind("prototype", "시제품·장치", []),
    kind("software", "컴퓨터 프로그램", [], { failed: true, notice: null }),
  ],
  chosen: [],
  others_notice: null,
  field: FIELD,
  dropped: 0,
  dropped_notice: null,
  ai: { ok: true, called: true, notice: null },
  applied: [],
};

afterEach(() => vi.unstubAllGlobals());

describe("종류", () => {
  it("추천이 있는 종류만 펼치고, 없는 종류는 이름과 '추천 없음' 한 줄 — 키보드로 편다", async () => {
    const { container } = renderWithProviders(<OutcomesCard view={VIEW} />);
    const button = (key: string) => within(screen.getByTestId(`outcomes-${key}`)).getByRole("button");
    expect(button("patent")).toHaveAttribute("aria-expanded", "true");
    expect(button("manual")).toHaveAttribute("aria-expanded", "true");
    const empty = button("prototype");
    expect(empty).toHaveAttribute("aria-expanded", "false");
    expect(empty).toHaveTextContent("시제품·장치 — 추천 없음");
    expect(button("software")).toHaveTextContent("컴퓨터 프로그램 — 확인하지 못함");
    const body = document.getElementById(empty.getAttribute("aria-controls")!)!;
    expect(body).not.toBeVisible();
    empty.focus();
    await userEvent.keyboard("{Enter}");
    expect(empty).toHaveAttribute("aria-expanded", "true");
    expect(body).toBeVisible();
    await userEvent.keyboard(" ");
    expect(body).not.toBeVisible();
    await expectNoA11yViolations(container);
  });

  it("나오는 구절·쓸 부서·적용 대상 — 부서를 모르면 빈칸(특허·논문은 줄이 없다)", () => {
    const { container } = renderWithProviders(<OutcomesCard view={VIEW} />);
    const manual = screen.getByTestId("outcomes-manual");
    expect(manual).toHaveTextContent("나온 곳: 연구방법");
    expect(manual).toHaveTextContent("“배수 점검 절차를 정리하여”");
    expect(manual).toHaveTextContent("쓸 부서시설처");
    expect(manual).toHaveTextContent("적용 대상선로 배수로");
    expect(manual).toHaveTextContent("근거: 지어낸 근거 조항");
    expect(manual).not.toHaveTextContent("비슷한 기존 건");
    expect(screen.getByTestId("outcomes-patent")).not.toHaveTextContent("쓸 부서");
    const rules = screen.getByTestId("outcomes-regulation");
    expect(rules).toHaveTextContent("쓸 부서비어 있음");
    expect(within(rules).getByText("비어 있음")).toHaveClass("sr-only"); // 화면에는 빈칸
    expect(rules).not.toHaveTextContent("적용 대상");
    expect(container.textContent).not.toMatch(/manual|prototype|patent-1|확인 필요/);
  });

  it("다른 종류를 고르면 저장만 된다고 알리고, 그것만으로는 [넣기] 를 누를 수 없다", async () => {
    renderWithProviders(<OutcomesCard view={VIEW} planTarget={{ planDocId: "d-plan", planVersion: 1 }} />);
    expect(screen.queryByTestId("outcomes-saved-only")).toBeNull();
    await userEvent.click(screen.getByRole("checkbox", { name: /「배수 점검 매뉴얼」/ }));
    expect(screen.getByTestId("outcomes-saved-only")).toHaveTextContent("매뉴얼·지침 1건");
    const apply = screen.getByRole("button", { name: "기대효과·활용방안에 넣기" });
    expect(apply).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: /「배수 감지 장치」/ }));
    expect(apply).toBeEnabled();
    expect(screen.getByTestId("outcomes-saved-only")).toHaveTextContent("특허·논문만");
  });

  it("규칙 함수", () => {
    expect(VIEW.branches.map(branchState)).toEqual(["1건", "1건", "1건", "추천 없음", "확인하지 못함"]);
    expect(savedOnly(VIEW, ["patent-1"])).toBe("");
    expect(savedOnly(VIEW, ["patent-1", "manual-1"])).toBe("매뉴얼·지침 1건");
    expect(canApply(VIEW, ["manual-1"])).toBe(false);
    expect(canApply(VIEW, ["patent-1"])).toBe(true);
  });

  it("옛 문서의 안내, 공유받은 사람은 고르지도 분야를 정하지도 못한다", () => {
    renderWithProviders(<OutcomesCard view={{ ...VIEW, others_notice: "다시 받으면 함께 추천합니다.", editable: false, shared: true, field: null }} />);
    expect(screen.getByText("다시 받으면 함께 추천합니다.")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByTestId("outcomes-field")).toBeNull();
  });
});

describe("과제 분야", () => {
  it("짐작은 제안으로만 — 아무것도 저장하지 않고, 눌러야 저장한다", async () => {
    const { calls } = mockFetch({ "/v1/outcomes/projects/p-1/field": { field: "management", field_label: "경영" } });
    renderWithProviders(<OutcomesCard view={VIEW} />);
    const box = screen.getByTestId("outcomes-field");
    expect(box).toHaveTextContent("앱이 짐작한 분야: 기술 — 맞습니까?");
    for (const b of within(box).getAllByRole("button")) expect(b).toHaveAttribute("aria-pressed", "false");
    expect(calls).toEqual([]);
    await userEvent.click(within(box).getByRole("button", { name: "경영" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(calls[0]!.init?.method).toBe("PUT");
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({ field: "management" });
  });

  it("확인한 값은 바꾸거나 지울 수 있다", async () => {
    const { calls } = mockFetch({ "/v1/outcomes/projects/p-1/field": { field: null, field_label: null } });
    renderWithProviders(<OutcomesCard view={{ ...VIEW, field: { ...FIELD, value: "technology", label: "기술" } }} />);
    const box = screen.getByTestId("outcomes-field");
    expect(box).toHaveTextContent("과제의 분야: 기술");
    expect(box).not.toHaveTextContent("짐작");
    const now = within(box).getByRole("button", { name: "기술" });
    expect(now).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(now); // 같은 값은 다시 보내지 않는다
    expect(calls).toEqual([]);
    await userEvent.click(within(box).getByRole("button", { name: "확인 지우기" }));
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(JSON.parse(String(calls[0]!.init?.body))).toEqual({ field: null });
    expect(within(box).getByRole("button", { name: "경영" })).toHaveFocus();
  });

  it("짐작이 없으면 고르라고만 하고, 저장하지 못하면 알린다", async () => {
    mockFetch({ "/v1/outcomes/projects/p-1/field": () => new Response(JSON.stringify({ detail: "저장하지 못했습니다." }), { status: 409 }) });
    renderWithProviders(<OutcomesCard view={{ ...VIEW, field: { ...FIELD, guess: null } }} />);
    const box = screen.getByTestId("outcomes-field");
    expect(box).toHaveTextContent("이 과제의 분야를 고르면");
    await userEvent.click(within(box).getByRole("button", { name: "기술" }));
    expect(await within(box).findByRole("alert")).toBeInTheDocument();
  });
});
