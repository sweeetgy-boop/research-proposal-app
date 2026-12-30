/** 저장하지 않은 것을 두고 화면을 떠날 때 묻는다 — 새로 고침·창 닫기는 브라우저의 창으로, 다른 메뉴와 뒤로 가기는 앱의 창으로.
 *  라우터가 `BrowserRouter` 라 길 막기(useBlocker)를 쓸 수 없어, 뒤로 가기는 같은 주소를 한 칸 더 쌓아 두고 그 칸이 빠질 때 묻는다. */
import * as React from "react";
import { useNavigate } from "react-router";

/** 이 화면을 떠나는 링크면 갈 주소 */
export function leavingTo(event: MouseEvent): string | null {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  const a = event.target instanceof Element ? event.target.closest("a") : null;
  if (!a || !a.href || a.target === "_blank" || a.hasAttribute("download")) return null;
  const url = new URL(a.href);
  if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return null;
  return url.pathname + url.search + url.hash;
}

const BACK = -1;
const MARK = "rraLeaveGuard";
/** 라우터가 칸마다 매긴 차례 — 0 이면 이 앱에서 처음 연 화면이다 */
const firstHere = () => !(history.state as { idx?: number } | null)?.idx;
const marked = () => !!(history.state as Record<string, unknown> | null)?.[MARK];
/** 같은 화면의 두 칸을 오갈 때 브라우저가 옛 자리로 스크롤을 되돌리지 않게 한다 */
const scroll = (mode: ScrollRestoration) => {
  if ("scrollRestoration" in history) history.scrollRestoration = mode;
};
const stack = () => {
  scroll("manual");
  history.pushState({ ...(history.state as object | null), [MARK]: true }, "");
};

/** 지금 묻고 있는 화면 — 링크가 아니라 코드로 옮기는 곳(알림 등)이 먼저 물어보게 */
let asker: ((to: string) => void) | null = null;
/** 떠나도 되는지 화면이 묻기로 했으면 true — 부른 쪽은 옮기지 않는다 */
export function askedToLeave(to: string): boolean {
  if (!asker || new URL(to, location.href).pathname === location.pathname) return false;
  asker(to);
  return true;
}

export interface LeaveGuard {
  /** 물어야 하는지 — 확인 창을 연다 */
  asking: boolean;
  leave: () => void;
  stay: () => void;
}

export function useLeaveGuard(active: boolean): LeaveGuard {
  const navigate = useNavigate();
  const [to, setTo] = React.useState<string | typeof BACK | null>(null);
  /** 쌓아 둔 칸을 앱이 스스로 빼는 중 — 사람이 누른 뒤로 가기가 아니다 */
  const undoing = React.useRef(false);
  const on = React.useRef(false);
  /** 사람이 떠나기로 했다 — 그 뒤로 가기를 다시 묻지 않는다 */
  const going = React.useRef(false);
  React.useEffect(() => {
    if (!active) return;
    on.current = true;
    going.current = false;
    asker = setTo;
    if (!marked()) {
      undoing.current = false;
      stack();
    }
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    const click = (e: MouseEvent) => {
      const next = leavingTo(e);
      if (!next) return;
      e.preventDefault();
      e.stopPropagation();
      setTo(next);
    };
    const pop = () => {
      if (marked() || going.current) return;
      if (undoing.current) stack();
      else setTo(BACK);
      undoing.current = false;
    };
    window.addEventListener("beforeunload", warn);
    window.addEventListener("popstate", pop);
    document.addEventListener("click", click, true);
    return () => {
      window.removeEventListener("beforeunload", warn);
      window.removeEventListener("popstate", pop);
      document.removeEventListener("click", click, true);
      // 물을 것이 없어졌으면 쌓아 둔 칸을 뺀다 — 뒤로 가기를 두 번 누르게 하지 않는다. 이미 다른 곳으로 갔으면 표시가 없다
      on.current = false;
      asker = null;
      setTo(null); // 물을 것이 없어졌으면 열려 있던 창도 닫는다
      setTimeout(() => {
        if (on.current) return;
        if (!marked()) return scroll("auto"); // 이미 떠났다 — 다음 화면에는 브라우저의 스크롤 되돌리기를 돌려준다
        undoing.current = true;
        window.addEventListener("popstate", () => setTimeout(() => !marked() && scroll("auto")), { once: true });
        history.back();
      });
    };
  }, [active]);
  return {
    asking: to !== null,
    stay: () => {
      if (to === BACK && !marked()) stack();
      setTo(null);
    },
    leave: () => {
      setTo(null);
      going.current = to !== null;
      // 이 창에서 처음 연 화면이면 돌아갈 곳이 없다 — 홈으로
      if (to === BACK) void (firstHere() ? navigate("/", { replace: true }) : navigate(BACK));
      else if (to) void navigate(to, { replace: marked() });
    },
  };
}
