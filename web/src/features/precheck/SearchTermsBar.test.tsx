/** ② 검색어 고치기 (ADR 0082) — 칩 출처 표시·삭제·추가(정리·상한)·다시 검색·되돌리기·모두 지웠을 때 막기. */
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { expectNoA11yViolations, renderWithProviders } from "@/test/utils";
import type { SearchTermsView } from "@/api/types-precheck";
import { EMPTY_TERMS_NOTE, LOCAL_TERMS_NOTE, SIMPLE_TERMS_NOTE, SearchTermsBar, chipLabel } from "./SearchTermsBar";
import { addTerm, cleanTerm, sameTerms, termLang } from "./searchTerms";

const VIEW: SearchTermsView = {
  edited: false,
  ko: [
    { text: "비둘기 유입 감지", origin: "auto" },
    { text: "조류 퇴치 설비", origin: "auto" },
  ],
  en: [{ text: "pigeon deterrent", origin: "auto" }],
  auto: { ko: ["비둘기 유입 감지", "조류 퇴치 설비"], en: ["pigeon deterrent"] },
  widened: ["비둘기"],
  limit: 5,
  max_chars: 40,
  sent: 3,
};

function setup(view: SearchTermsView = VIEW, pending = false) {
  const onSearch = vi.fn();
  const onReset = vi.fn();
  const onCancel = vi.fn();
  const utils = renderWithProviders(<SearchTermsBar view={view} pending={pending} elapsed={7} onCancel={onCancel} onSearch={onSearch} onReset={onReset} />);
  return { ...utils, onSearch, onReset, onCancel };
}
const chips = () => screen.getAllByTestId("term-chip").map((c) => `${c.getAttribute("data-origin")}:${c.textContent}`);

describe("검색어 규칙", () => {
  it("특수문자·검색 연산자를 빼고 언어를 가린다", () => {
    expect(cleanTerm('  "조류" | 퇴치!  ')).toBe("조류 퇴치");
    expect(cleanTerm("bird AND (deterrent)")).toBe("bird deterrent");
    expect(cleanTerm("<script>")).toBe("script");
    expect(cleanTerm("!!!")).toBe("");
    expect(termLang("LiDAR 검측")).toBe("ko");
    expect(termLang("track geometry")).toBe("en");
    expect(termLang("2026")).toBeNull();
  });

  it("추가: 중복·상한·길이를 막는다", () => {
    const base = { ko: ["가", "나", "다", "라", "마"], en: [] };
    expect(addTerm(base, "바").error).toMatch(/국문 검색어는 5개까지/);
    expect(addTerm(base, "new term").terms.en).toEqual(["new term"]);
    expect(addTerm({ ko: ["조류 퇴치"], en: [] }, " 조류  퇴치 ").error).toBe("이미 있는 검색어입니다.");
    expect(addTerm({ ko: [], en: [] }, "가".repeat(41)).error).toBe("검색어는 40자까지입니다.");
    expect(addTerm({ ko: [], en: [] }, "###").error).toMatch(/쓸 수 있는 글자가 없습니다/);
    expect(sameTerms({ ko: ["A b"], en: [] }, { ko: ["a  B"], en: [] })).toBe(true);
  });
});

describe("② 검색어 칩", () => {
  it("지금 쓰인 검색어를 출처와 함께 보인다 — 자동·자동으로 넓힘 (axe 0)", async () => {
    const { container } = setup();
    expect(chips()).toEqual(["auto:비둘기 유입 감지자동", "auto:조류 퇴치 설비자동", "auto:pigeon deterrent자동", "widened:비둘기자동으로 넓힘"]);
    expect(screen.getByRole("button", { name: "다시 검색" })).toBeDisabled(); // 바꾼 것이 없다
    expect(screen.queryByRole("button", { name: "처음 검색어로 되돌리기" })).toBeNull();
    expect(screen.getByText(/검색어와 무관하게 제안 내용으로 판정합니다/)).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("× 로 지우고 입력 칸으로 더한 뒤 [다시 검색] — 직접 넣은 것은 '직접 추가'", async () => {
    const { onSearch } = setup();
    await userEvent.click(screen.getByRole("button", { name: "검색어 ‘조류 퇴치 설비’ 삭제" }));
    await userEvent.type(screen.getByLabelText("추가할 검색어"), '"버드 스파이크"{enter}');
    await userEvent.type(screen.getByLabelText("추가할 검색어"), "bird spike");
    await userEvent.click(screen.getByRole("button", { name: "추가" }));
    expect(chips()).toEqual(["auto:비둘기 유입 감지자동", "user:버드 스파이크직접 추가", "auto:pigeon deterrent자동", "user:bird spike직접 추가", "widened:비둘기자동으로 넓힘"]);
    expect(screen.getByText(/\[다시 검색\] 을 눌러야 반영됩니다/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "다시 검색" }));
    expect(onSearch).toHaveBeenCalledWith({ ko: ["비둘기 유입 감지", "버드 스파이크"], en: ["pigeon deterrent", "bird spike"] });
  });

  it("검색어를 모두 지우면 다시 검색을 막고 안내한다", async () => {
    const { onSearch } = setup({ ...VIEW, en: [], auto: { ko: VIEW.auto.ko, en: [] }, widened: [] });
    for (const name of ["검색어 ‘비둘기 유입 감지’ 삭제", "검색어 ‘조류 퇴치 설비’ 삭제"]) await userEvent.click(screen.getByRole("button", { name }));
    expect(screen.getByTestId("search-terms-error")).toHaveTextContent(EMPTY_TERMS_NOTE);
    expect(screen.getByRole("button", { name: "다시 검색" })).toBeDisabled();
    expect(onSearch).not.toHaveBeenCalled();
    // 되돌리기는 열려 있다
    expect(screen.getByRole("button", { name: "처음 검색어로 되돌리기" })).toBeEnabled();
  });

  it("상한을 넘기면 추가하지 않고 이유를 알린다. 고친 상태에서는 [처음 검색어로 되돌리기]", async () => {
    const full: SearchTermsView = {
      ...VIEW,
      edited: true,
      ko: ["가", "나", "다", "라", "마"].map((t, i) => ({ text: `${t}검색어`, origin: i < 2 ? "auto" : "user" })),
    };
    const { onReset } = setup(full);
    await userEvent.type(screen.getByLabelText("추가할 검색어"), "여섯째{enter}");
    expect(screen.getByTestId("search-terms-error")).toHaveTextContent("국문 검색어는 5개까지");
    expect(screen.getAllByTestId("term-chip").filter((c) => c.getAttribute("data-origin") === "user")).toHaveLength(3);
    await userEvent.click(screen.getByRole("button", { name: "처음 검색어로 되돌리기" }));
    expect(onReset).toHaveBeenCalled();
  });

  it("검색 중에는 진행 표시와 [취소] — 칩과 버튼은 잠긴다", async () => {
    const { onCancel } = setup(VIEW, true);
    const status = screen.getByText(/다시 검색 — 응답 기다리는 중 · 경과 7초/).closest('[role="status"]') as HTMLElement;
    expect(status).not.toBeNull();
    expect(screen.getByRole("button", { name: "추가" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "검색어 ‘조류 퇴치 설비’ 삭제" })).toBeDisabled();
    await userEvent.click(within(status).getByRole("button", { name: "취소" }));
    expect(onCancel).toHaveBeenCalled();
  });

  it("검색어는 HTML 로 해석하지 않는다", () => {
    const { container } = setup({ ...VIEW, ko: [{ text: "<b>굵게</b>", origin: "user" }], edited: true });
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByText("<b>굵게</b>")).toBeInTheDocument();
  });
});

describe("자동 검색어가 단순하게 만들어졌을 때 (ADR 0083)", () => {
  it("안내를 보이고, 검색어를 고치기 시작하면 감춘다 (axe 0)", async () => {
    const { container } = setup({ ...VIEW, simple: true, widened: [] });
    expect(screen.getByTestId("search-terms-simple")).toHaveTextContent(SIMPLE_TERMS_NOTE);
    expect(SIMPLE_TERMS_NOTE).toBe("자동 검색어가 단순하게 만들어졌습니다. 고쳐서 다시 검색해 보세요.");
    await expectNoA11yViolations(container);
    await userEvent.click(screen.getByRole("button", { name: "검색어 ‘조류 퇴치 설비’ 삭제" }));
    expect(screen.queryByTestId("search-terms-simple")).toBeNull();
  });

  it("모델이 만든 검색어나 제안자가 고친 검색어에는 안내가 없다", () => {
    setup(VIEW);
    expect(screen.queryByTestId("search-terms-simple")).toBeNull();
  });
});

describe("② 자동 검색어를 만든 쪽 표시 (ADR 0085)", () => {
  it("외부 AI 가 만든 검색어(source ai·값 없음)는 종전처럼 '자동' 만 보인다", () => {
    setup({ ...VIEW, source: "ai" });
    expect(screen.getAllByTestId("term-chip")[0]).toHaveAttribute("data-source", "ai");
    expect(chips()[0]).toBe("auto:비둘기 유입 감지자동");
    expect(screen.queryByTestId("search-terms-local")).toBeNull();
  });

  it("로컬 모델이 만든 검색어는 칩에 '자동 · 로컬 모델' 과 안내 한 줄", () => {
    setup({ ...VIEW, source: "local" });
    expect(chips().slice(0, 3)).toEqual(["auto:비둘기 유입 감지자동 · 로컬 모델", "auto:조류 퇴치 설비자동 · 로컬 모델", "auto:pigeon deterrent자동 · 로컬 모델"]);
    expect(screen.getAllByTestId("term-chip")[0]).toHaveAttribute("data-source", "local");
    expect(screen.getByTestId("search-terms-local")).toHaveTextContent(LOCAL_TERMS_NOTE);
    expect(screen.queryByTestId("search-terms-simple")).toBeNull();
  });

  it("규칙 검색어는 칩에 '자동 · 단순' 과 고쳐 보라는 안내", () => {
    setup({ ...VIEW, source: "rule", simple: true });
    expect(chips()[0]).toBe("auto:비둘기 유입 감지자동 · 단순");
    expect(screen.getByTestId("search-terms-simple")).toHaveTextContent(SIMPLE_TERMS_NOTE);
    expect(screen.queryByTestId("search-terms-local")).toBeNull();
  });

  it("직접 추가한 칩에는 출처 표시를 붙이지 않는다", () => {
    expect(chipLabel("user", "local")).toBe("직접 추가");
    expect(chipLabel("auto", "local")).toBe("자동 · 로컬 모델");
    expect(chipLabel("auto", undefined)).toBe("자동");
  });
});
