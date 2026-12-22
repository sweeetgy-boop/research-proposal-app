/** 잠긴 연구계획서(ADR 0108)에는 예상 성과를 넣을 수 없다 — 넣을 대상에서 뺀다. 자료는 지어낸 것이다. */
import { latestPlanId, proposalRunId } from "./model";

describe("잠긴 연구계획서와 예상 성과 넣기", () => {
  it("넣을 계획서는 열 수 있는 것 가운데 가장 최근 것, 잠긴 것뿐이면 없음", () => {
    const run = { doc_id: "r-1", kind: "proposal", source: "run" as const };
    const open = { doc_id: "d-1", kind: "research_plan", updated_at: "2026-12-01" };
    const locked = { doc_id: "d-2", kind: "research_plan", updated_at: "2026-12-20", locked: true };
    expect(latestPlanId({ id: "p-1", documents: [run, open, locked] })).toBe("d-1");
    expect(latestPlanId({ id: "p-1", documents: [run, locked] })).toBeNull();
    expect(latestPlanId({ id: "p-1", documents: [run, open, { ...locked, locked: false }] })).toBe("d-2");
    expect(proposalRunId({ id: "p-1", documents: [run, locked] })).toBe("r-1"); // 받기의 출처(제안서)는 그대로
  });
});
