/** ② 관련 연구 접기·행별 이유 (ADR 0083) — 유사과제 표와 같은 규칙: 관련 낮은 행은 접고(지우지 않는다), 왜 나왔는지 한 줄을 보이고,
 *  남는 행이 없으면 "관련 연구 없음". [차별화에 참고] 로 고른 행은 접지 않는다. */
import * as React from "react";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations, renderWithProviders } from "@/test/utils";
import type { RelatedResearch } from "@/api/types";
import { RelatedResearchList } from "./RelatedResearchList";

function paper(id: string, title: string, over: Partial<RelatedResearch> = {}): RelatedResearch {
  return {
    doc_id: id,
    title,
    source: "scienceon",
    source_label: "ScienceON",
    doc_type: "paper",
    year: 2024,
    similarity: 0.88,
    url: null,
    live: false,
    fold: false,
    why: "겹친 핵심어 없음 — 글 전체의 뜻이 비슷하다고 계산되어 나온 자료입니다",
    match: "",
    relevance_label: "낮음",
    ...over,
  };
}

const ROWS = [
  paper("scienceon:1", "비둘기 퇴치 장치", { why: "겹친 핵심어: 비둘기, 퇴치", match: "비둘기 유입을 <b>막는</b> 장치.", widened: true, relevance_label: "보통" }),
  paper("scienceon:2", "빌딩 수요관리 연구", { fold: true }),
  paper("kipris_kr:3", "야생동물 감지 장치", { fold: true }),
];

function Harness({ items, initial = [] }: { items: RelatedResearch[]; initial?: string[] }) {
  const [ids, setIds] = React.useState<string[]>(initial);
  return <RelatedResearchList items={items} selected={ids} onToggle={(id, on) => setIds((cur) => (on ? [...cur, id] : cur.filter((x) => x !== id)))} />;
}

describe("② 관련 연구 — 관련 낮은 행 접기", () => {
  it("관련 낮은 행은 접혀 있고 [더 보기] 로 펼친다 — 지우지 않는다 (axe 0)", async () => {
    const { container } = renderWithProviders(<Harness items={ROWS} />);
    expect(screen.getByRole("heading", { name: "관련 연구 1건" })).toBeInTheDocument();
    expect(screen.getAllByTestId("related-research-row")).toHaveLength(1);
    const toggle = screen.getByTestId("research-low-toggle");
    expect(toggle).toHaveTextContent("관련 낮은 자료 2건 더 보기");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(toggle);
    expect(screen.getAllByTestId("related-research-row")).toHaveLength(3);
    expect(toggle).toHaveTextContent("관련 낮은 자료 2건 접기");
    expect(screen.getAllByTestId("related-research-row").filter((r) => r.getAttribute("data-low") === "true")).toHaveLength(2);
    await expectNoA11yViolations(container);
  });

  it("행마다 왜 나왔는지 한 줄·겹친 문장·넓힌 검색어 표시 — 문서 글은 텍스트로만", () => {
    const { container } = renderWithProviders(<Harness items={ROWS} />);
    const row = screen.getAllByTestId("related-research-row")[0]!;
    expect(within(row).getByTestId("research-why")).toHaveTextContent("겹친 핵심어: 비둘기, 퇴치");
    expect(within(row).getByTestId("research-match")).toHaveTextContent("비둘기 유입을 <b>막는</b> 장치.");
    expect(within(row).getByText("넓힌 검색어로 찾음")).toBeInTheDocument();
    expect(row).toHaveTextContent("관련도 보통");
    expect(container.querySelector("b")).toBeNull();
  });

  it("남는 행이 없으면 '관련 연구 없음' 과 [더 보기]", async () => {
    renderWithProviders(<Harness items={ROWS.slice(1)} />);
    expect(screen.getByTestId("no-research")).toHaveTextContent("관련 연구 없음");
    expect(screen.getByTestId("no-research")).toHaveTextContent("관련이 낮은 자료 2건은 접어 두었습니다");
    expect(screen.queryAllByTestId("related-research-row")).toHaveLength(0);
    await userEvent.click(screen.getByTestId("research-low-toggle"));
    expect(screen.getAllByTestId("related-research-row")).toHaveLength(2);
    expect(screen.queryByTestId("no-research")).toBeNull();
  });

  it("[차별화에 참고] 로 고른 행은 접지 않는다", async () => {
    renderWithProviders(<Harness items={ROWS} initial={["scienceon:2"]} />);
    expect(screen.getAllByTestId("related-research-row")).toHaveLength(2);
    expect(screen.getByTestId("research-low-toggle")).toHaveTextContent("관련 낮은 자료 1건 더 보기");
    // 펼쳐서 고르면 접힌 쪽에서 나온다
    await userEvent.click(screen.getByTestId("research-low-toggle"));
    await userEvent.click(screen.getByRole("checkbox", { name: /야생동물 감지 장치/ }));
    expect(screen.queryByTestId("research-low-toggle")).toBeNull();
    expect(screen.getByRole("heading", { name: "관련 연구 3건" })).toBeInTheDocument();
  });

  it("새 칸이 없는 옛 응답은 종전처럼 모두 보인다", () => {
    const old: RelatedResearch[] = ROWS.map((r) => ({
      doc_id: r.doc_id,
      title: r.title,
      source: r.source,
      source_label: r.source_label,
      doc_type: r.doc_type,
      year: r.year,
      similarity: r.similarity,
      url: r.url,
    }));
    renderWithProviders(<Harness items={old} />);
    expect(screen.getAllByTestId("related-research-row")).toHaveLength(3);
    expect(screen.queryByTestId("research-low-toggle")).toBeNull();
    expect(screen.queryByTestId("research-why")).toBeNull();
  });
});
