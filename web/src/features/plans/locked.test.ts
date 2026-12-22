/** 잠긴 문서(ADR 0108)는 자가 점검의 대상이 아니다 — 과제 폴더 단추와 "가장 최근 연구계획서"에서 뺀다. 자료는 지어낸 것이다. */
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, projectActionsFor } from "@/app/registry";
import { feature } from "./feature";
import { latestPlanId } from "./model";

const RUN = { doc_id: "20261201090000-abcd1234", kind: "proposal", source: "run" as const };
const OLD = { doc_id: "d-old000000000", kind: "research_plan", source: "doc" as const, updated_at: "2026-12-01T00:00:00+00:00" };
const NEWER_LOCKED = { doc_id: "d-new000000000", kind: "research_plan", source: "doc" as const, updated_at: "2026-12-20T00:00:00+00:00", locked: true };

describe("잠긴 연구계획서", () => {
  it("가장 최근 것이 잠겼으면 그 앞의 열 수 있는 계획서를 고른다", () => {
    expect(latestPlanId({ id: "p-1", documents: [RUN, OLD, NEWER_LOCKED] })).toBe(OLD.doc_id);
    expect(latestPlanId({ id: "p-1", documents: [RUN, { ...NEWER_LOCKED, locked: false }, OLD] })).toBe(NEWER_LOCKED.doc_id);
  });

  it("잠긴 계획서뿐이면 자가 점검 단추가 없다(이어 쓰기는 제안서가 있으면 그대로)", () => {
    const reg = buildRegistry([feature]);
    const labels = (p: ProjectRef) => projectActionsFor(reg, p, { role: "guest" }).map((a) => a.label);
    expect(latestPlanId({ id: "p-1", documents: [RUN, NEWER_LOCKED] })).toBeNull();
    expect(labels({ id: "p-1", documents: [RUN, NEWER_LOCKED] })).toEqual(["연구계획서로 이어 쓰기"]);
    expect(labels({ id: "p-1", documents: [RUN, OLD, NEWER_LOCKED] })).toEqual(["연구계획서로 이어 쓰기", "평가 기준으로 자가 점검"]);
  });
});
