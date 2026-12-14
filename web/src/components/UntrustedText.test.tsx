import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { UntrustedText } from "./UntrustedText";

describe("UntrustedText bold", () => {
  it("서버가 준 구절만 <strong> 으로 감싸고 글자는 그대로 둔다", () => {
    const { container } = render(<UntrustedText as="p" text="정확도를 95% 이상으로 높임." bold={["95% 이상"]} />);
    const strong = container.querySelectorAll("strong");
    expect(strong).toHaveLength(1);
    expect(strong[0]!.textContent).toBe("95% 이상");
    expect(container.textContent).toBe("정확도를 95% 이상으로 높임.");
  });

  it("bold 가 없거나 비면 예전처럼 텍스트 노드 하나", () => {
    const { container } = render(<UntrustedText text="예전 문장임." bold={[]} />);
    expect(container.querySelector("strong")).toBeNull();
    expect(container.textContent).toBe("예전 문장임.");
  });

  it("HTML 은 해석하지 않는다 — 굵은 구절 안에서도", () => {
    const { container } = render(<UntrustedText text="값 <b>x</b> 를 봄." bold={["<b>x</b>"]} />);
    expect(container.querySelector("b")).toBeNull();
    expect(container.querySelector("strong")!.textContent).toBe("<b>x</b>");
  });
});
