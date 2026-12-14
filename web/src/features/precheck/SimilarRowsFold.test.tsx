/** ② 표시 범위 (ADR 0081) — 관련 낮은 행은 접고, 왜 나왔는지 한 줄을 보이고, 남는 행이 없으면 "유사과제 없음". */
import { useState } from "react";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, renderWithProviders } from "@/test/utils";
import type { PrecheckAlert, SimilarChoiceValue } from "@/api/types";
import type { ChoiceMap } from "./model";
import { SimilarRowsTable } from "./SimilarRowsTable";

function row(id: string, title: string, over: Partial<PrecheckAlert> = {}): PrecheckAlert {
  return {
    doc_id: id,
    title,
    tier: "national_rnd",
    similarity: 0.86,
    blocking: false,
    basis: "abstract",
    keywords: [],
    status: null,
    status_label: null,
    own_detail: null,
    tier_label: "국가R&D",
    live: false,
    level: "near",
    level_label: "근접",
    level_basis: "rule",
    relevance_label: "낮음",
    source_label: "NTIS",
    fold: false,
    why: "겹친 핵심어 없음 — 글 전체의 뜻이 비슷하다고 계산되어 나온 자료입니다",
    match: "",
    ...over,
  } as PrecheckAlert;
}

const ROWS = [
  row("ntis:1", "비둘기 침투방지 장치", { keywords: ["비둘기", "퇴치"], why: "겹친 핵심어: 비둘기, 퇴치", match: "비둘기 유입을 <b>막는</b> 장치.", widened: true }),
  row("ntis:2", "전차선 검측 장치", { fold: true }),
  row("own:3", "출입문 시험 장치", { fold: true, why: "겹친 핵심어 없음 — 글 전체의 뜻이 비슷하다고 계산되어 나온 자료입니다 · 제목과 몇 줄뿐인 기록이라 판단 근거가 적습니다" }),
];

function Harness({ alerts }: { alerts: PrecheckAlert[] }) {
  const [choices, setChoices] = useState<ChoiceMap>({});
  const onChoose = (id: string, c: SimilarChoiceValue | null) =>
    setChoices((cur) => {
      const next = { ...cur };
      if (c === null) delete next[id];
      else next[id] = c;
      return next;
    });
  return <SimilarRowsTable alerts={alerts} choices={choices} onChoose={onChoose} />;
}

describe("② 유사과제 표 — 관련 낮은 행 접기", () => {
  it("접힌 행은 기본 목록에 없고, 더 보기로 펼친다. 지우지 않는다 (axe 0)", async () => {
    const { container } = renderWithProviders(<Harness alerts={ROWS} />);
    expect(screen.getAllByTestId("similar-row")).toHaveLength(1);
    const toggle = screen.getByTestId("low-toggle");
    expect(toggle).toHaveTextContent("관련 낮은 자료 2건 더 보기");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    const rows = screen.getAllByTestId("similar-row");
    expect(rows).toHaveLength(3);
    expect(rows.map((r) => r.getAttribute("data-low"))).toEqual([null, "true", "true"]);
    expect(screen.getByTestId("low-toggle")).toHaveTextContent("관련 낮은 자료 2건 접기");
    await expectNoA11yViolations(container);
  });

  it("행마다 왜 나왔는지 한 줄 — 겹친 핵심어·겹친 문장(HTML 로 해석하지 않는다)·넓힌 검색어 표시", async () => {
    const { container } = renderWithProviders(<Harness alerts={ROWS} />);
    const first = screen.getAllByTestId("similar-row")[0]!;
    expect(within(first).getByTestId("why")).toHaveTextContent("겹친 핵심어: 비둘기, 퇴치");
    expect(within(first).getByTestId("match")).toHaveTextContent("겹친 문장: “비둘기 유입을 <b>막는</b> 장치.”");
    expect(within(first).getByText("넓힌 검색어로 찾음")).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
    await userEvent.click(screen.getByTestId("low-toggle"));
    const thin = screen.getAllByTestId("similar-row")[2]!;
    expect(within(thin).getByTestId("why")).toHaveTextContent("겹친 핵심어 없음");
    expect(within(thin).getByTestId("why")).toHaveTextContent("제목과 몇 줄뿐인 기록");
    expect(within(thin).queryByTestId("match")).toBeNull();
  });

  it("남는 행이 없으면 억지로 채우지 않고 '유사과제 없음' — 접힌 자료는 볼 수 있다", async () => {
    renderWithProviders(<Harness alerts={ROWS.slice(1)} />);
    expect(screen.getByTestId("no-similar")).toHaveTextContent("유사과제 없음");
    expect(screen.getByTestId("no-similar")).toHaveTextContent("관련이 낮은 자료 2건은 접어 두었습니다");
    expect(screen.queryAllByTestId("similar-row")).toHaveLength(0);
    await userEvent.click(screen.getByTestId("low-toggle"));
    expect(screen.getAllByTestId("similar-row")).toHaveLength(2);
  });

  it("접힌 행을 [유사함] 으로 고르면 기본 목록으로 올라온다", async () => {
    renderWithProviders(<Harness alerts={ROWS} />);
    await userEvent.click(screen.getByTestId("low-toggle"));
    const low = screen.getAllByTestId("similar-row")[1]!;
    await userEvent.click(within(low).getByRole("button", { name: "유사함" }));
    expect(screen.getByTestId("low-toggle")).toHaveTextContent("관련 낮은 자료 1건 접기");
    await userEvent.click(screen.getByTestId("low-toggle"));
    expect(screen.getAllByTestId("similar-row")).toHaveLength(2); // 고른 행은 접혀도 보인다
  });

  it("접을 행이 없으면 종전 그대로 — 더 보기 없음", () => {
    renderWithProviders(<Harness alerts={[ROWS[0]!]} />);
    expect(screen.getAllByTestId("similar-row")).toHaveLength(1);
    expect(screen.queryByTestId("low-toggle")).toBeNull();
  });
});
