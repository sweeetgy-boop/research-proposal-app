import { render, screen } from "@testing-library/react";
import { useRevealOnError } from "./useRevealOnError";

function Harness({ error }: { error: unknown }) {
  const ref = useRevealOnError(error);
  return (
    <div ref={ref} tabIndex={-1} data-testid="box">
      {error ? <p role="alert">오류</p> : null}
    </div>
  );
}

describe("useRevealOnError", () => {
  let scroll: ReturnType<typeof vi.fn>;
  const original = Element.prototype.scrollIntoView;
  beforeEach(() => {
    scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll as unknown as Element["scrollIntoView"];
  });
  afterEach(() => {
    Element.prototype.scrollIntoView = original;
  });

  it("오류가 없으면 스크롤·포커스하지 않는다", () => {
    render(<Harness error={null} />);
    expect(scroll).not.toHaveBeenCalled();
    expect(screen.getByTestId("box")).not.toHaveFocus();
  });

  it("오류가 생기면 보이는 곳으로 스크롤하고 포커스를 옮긴다 — 같은 오류로 다시 그려도 한 번만", () => {
    const { rerender } = render(<Harness error={null} />);
    const err = new Error("x");
    rerender(<Harness error={err} />);
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({
      block: "nearest",
      behavior: "smooth",
    });
    expect(screen.getByTestId("box")).toHaveFocus();
    rerender(<Harness error={err} />);
    expect(scroll).toHaveBeenCalledTimes(1);
    rerender(<Harness error={new Error("y")} />);
    expect(scroll).toHaveBeenCalledTimes(2);
  });

  it("움직임 줄이기 설정이면 바로 스크롤", () => {
    const mm = window.matchMedia;
    const stub = (q: string) => ({ matches: q.includes("reduce"), media: q });
    Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: stub });
    try {
      render(<Harness error={new Error("x")} />);
      expect(scroll).toHaveBeenCalledWith({ block: "nearest", behavior: "auto" });
    } finally {
      Object.defineProperty(window, "matchMedia", { configurable: true, writable: true, value: mm });
    }
  });
});
