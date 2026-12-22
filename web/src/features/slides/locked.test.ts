/** 잠긴 문서(ADR 0108)는 발표자료의 근거가 되지 않는다 — 근거가 잠긴 문서뿐이면 만들기 단추가 없다. 자료는 지어낸 것이다. */
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, projectActionsFor } from "@/app/registry";
import { feature } from "./feature";
import { hasSourceDoc } from "./model";

describe("잠긴 문서와 발표자료 근거", () => {
  it("근거 문서가 잠긴 것뿐이면 단추 없음, 열 수 있는 근거가 하나라도 있으면 그대로", () => {
    const reg = buildRegistry([feature]);
    const labels = (p: ProjectRef) => projectActionsFor(reg, p, { role: "guest" }).map((a) => a.label);
    const lockedReport = { doc_id: "d-x", kind: "report", source: "doc" as const, locked: true };
    const openPlan = { doc_id: "d-y", kind: "research_plan", source: "doc" as const };
    expect(hasSourceDoc({ id: "p-x", documents: [lockedReport] })).toBe(false);
    expect(labels({ id: "p-x", documents: [lockedReport] })).toEqual([]);
    expect(hasSourceDoc({ id: "p-x", documents: [lockedReport, openPlan] })).toBe(true);
    expect(labels({ id: "p-x", documents: [lockedReport, openPlan] })).toEqual(["보고회 발표자료 만들기"]);
  });
});
