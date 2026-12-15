import * as React from "react";

/** 오류가 새로 생기면 그 안내를 화면 안으로 스크롤하고 포커스를 옮긴다.
 *  긴 화면 아래쪽 단추(좁은 화면의 아래 이동 막대 등)를 눌렀는데 오류 안내는 맨 위에만 떠서 "반응이 없는" 것처럼
 *  보이던 문제(2026-12-15 모바일 점검 C). 이미 보이는 곳에 있으면 스크롤하지 않는다(block: "nearest").
 *  돌려준 ref 는 tabIndex={-1} 인 감싸는 요소에 단다. */
export function useRevealOnError<T extends HTMLElement = HTMLDivElement>(error: unknown): React.RefObject<T | null> {
  const ref = React.useRef<T>(null);
  React.useEffect(() => {
    if (!error) return;
    const el = ref.current;
    if (!el) return;
    const reduce = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    el.scrollIntoView?.({
      block: "nearest",
      behavior: reduce ? "auto" : "smooth",
    });
    el.focus({ preventScroll: true });
  }, [error]);
  return ref;
}
