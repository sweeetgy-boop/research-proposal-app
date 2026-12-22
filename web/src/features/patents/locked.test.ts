/** 잠긴 문서(ADR 0108)는 선행기술 조사의 대상으로 고를 수 없다. 자료는 지어낸 것이다. */
import { sourcesOf } from "./model";

describe("잠긴 문서와 조사 대상 고르기", () => {
  it("고르는 목록에 잠긴 연구계획서가 없다", () => {
    const project = {
      id: "p-aaaaaaaaaaaa",
      documents: [
        { doc_id: "r-run1", kind: "proposal", source: "run" as const, title: "지어낸 제안서", updated_at: "2026-12-01" },
        { doc_id: "d-plan00000001", kind: "research_plan", title: "열리는 계획서", updated_at: "2026-12-10" },
        { doc_id: "d-plan00000002", kind: "research_plan", title: "잠긴 계획서", updated_at: "2026-12-20", locked: true },
      ],
    };
    const found = sourcesOf(project);
    expect(found.map((s) => [s.origin, s.id])).toEqual([
      ["plan", "d-plan00000001"],
      ["run", "r-run1"],
    ]);
    expect(found.map((s) => s.label).join(" ")).not.toContain("잠긴 계획서");
    expect(sourcesOf({ id: "p-x", documents: [{ doc_id: "d-plan00000002", kind: "research_plan", locked: true }] })).toEqual([]);
  });
});
