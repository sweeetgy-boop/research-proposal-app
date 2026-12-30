/** 단추가 사라지거나 잠긴 뒤 초점을 둘 곳 — 글쇠로 쓰는 사람이 화면의 처음으로 되돌아가지 않게 한다. */
import * as React from "react";

export const focusOn = (id: string) => document.getElementById(id)?.focus({ preventScroll: true });
/** 화면이 다시 그려진 뒤 그 자리로 */
export const focusSoon = (id: string) => requestAnimationFrame(() => focusOn(id));

/** 초점이 있던 줄이 사라지면 그다음 줄로, 줄이 없으면 정한 자리로 옮긴다. 다른 곳을 쓰고 있으면 그대로 둔다 */
export function useNextFocus(rows: string[], otherwise: string) {
  const before = React.useRef(rows);
  /** 마지막으로 초점이 있던 줄 */
  const here = React.useRef("");
  React.useEffect(() => {
    const note = (e: FocusEvent) => {
      here.current = before.current.find((id) => document.getElementById(id)?.contains(e.target as Node)) ?? "";
    };
    document.addEventListener("focusin", note);
    return () => document.removeEventListener("focusin", note);
  }, []);
  React.useEffect(() => {
    const at = before.current.indexOf(here.current);
    before.current = rows;
    const lost = !document.activeElement || document.activeElement === document.body;
    if (lost && at >= 0 && !rows.includes(here.current)) focusOn(rows[Math.min(at, rows.length - 1)] ?? otherwise);
  });
}
