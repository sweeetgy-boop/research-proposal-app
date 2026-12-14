import { describe, expect, it } from "vitest";
import { boldSegments } from "./bold";

const TEXT = "검지 정확도를 95% 이상으로 높이고 보수 주기를 줄이는 것을 목표로 함.";

describe("boldSegments", () => {
  it("구절만 굵게 나누고 이어 붙이면 원래 글이다", () => {
    const segs = boldSegments(TEXT, ["보수 주기", "95% 이상"]);
    expect(segs.map((s) => s.text).join("")).toBe(TEXT);
    expect(segs.filter((s) => s.bold).map((s) => s.text)).toEqual(["95% 이상", "보수 주기"]);
  });

  it("글에 없는 구절·빈 구절·겹치는 구절은 건너뛴다", () => {
    const segs = boldSegments(TEXT, ["없는 구절", "", "95% 이상", "95%"]);
    expect(segs.filter((s) => s.bold).map((s) => s.text)).toEqual(["95% 이상"]);
  });

  it("구절이 없으면 글 전체가 한 조각", () => {
    expect(boldSegments(TEXT, [])).toEqual([{ text: TEXT, bold: false }]);
    expect(boldSegments(TEXT, undefined)).toEqual([{ text: TEXT, bold: false }]);
    expect(boldSegments("", ["x"])).toEqual([{ text: "", bold: false }]);
  });
});
