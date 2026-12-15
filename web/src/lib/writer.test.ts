import { describe, expect, it } from "vitest";
import { reviewStalled, writerReasonLabel } from "./writer";

describe("AI 응답 지연 (ADR 0089)", () => {
  it("로컬 대체 사유 timeout 은 '응답 지연'", () => {
    expect(writerReasonLabel("timeout")).toBe("응답 지연");
  });
  it("최종 검토가 멈춘 것은 검토가 끝난 뒤에만 알린다", () => {
    expect(reviewStalled(true, false)).toBe(true);
    expect(reviewStalled(true, true)).toBe(false);
    expect(reviewStalled(false, false)).toBe(false);
    expect(reviewStalled(undefined, false)).toBe(false);
  });
});
