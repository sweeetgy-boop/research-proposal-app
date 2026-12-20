/** 모든 화면 오른쪽 아래의 [오류·건의] 단추 (ADR 0098) — 화면 틀(Layout)이 `globalButtons` 로 그린다.
 *  - 아래에 붙은 막대(단계 이동·저장·요약 막대)와 겹치지 않게 그 위로 올라가고, 스크롤이 멈추면 본문 조작 요소
 *    (입력 칸·글 칸 크기 조절 모서리·단추)도 가리지 않는 자리로 옮긴다(`clearance.ts`, 좁은 화면 360px 포함).
 *    빈자리가 없으면(글 칸이 촘촘한 화면) 오른쪽 끝으로 밀려 가장자리만 보인다 — 스크롤이 멈출 때마다 다시 재고,
 *    키보드로 오면 다 보인다.
 *  - 로그인 전에 누르면 로그인 창을 띄우고, 로그인하면 이어서 대화상자를 연다.
 *  - 메뉴의 "오류·건의"도 같은 대화상자를 연다(`openBus.ts`). 대화상자는 처음 열 때 나눠 받는다. */
import * as React from "react";
import { MessageSquareWarning } from "lucide-react";
import { useLocation } from "react-router";
import { useRegistry, useServerFeatures } from "@/app/useFeatures";
import { useRequireLogin } from "@/features/auth/useRequireLogin";
import { cn } from "@/lib/utils";
import { BASE_GAP, clearBottom, modalOpen, restSpot, type RestSpot } from "./clearance";
import { onOpenFeedback } from "./openBus";
import { pathForReport, screenNameFor } from "./screenName";

const FeedbackDialog = React.lazy(() => import("./FeedbackDialog"));

export const BUTTON_LABEL = "오류·건의";

/** 스크롤·크기 바뀜·화면 바뀜이 멈춘 뒤 본문 조작 요소까지 피하는 계산을 하는 때(ms) */
export const REST_DELAY = 180;

/** 단추 자리 — 두 가지로 잰다.
 *  - 매 프레임(스크롤·크기 바뀜·화면 바뀜마다 한 번): 아래에 붙은 막대만 피한다. 직전에 멈춘 자리보다 낮추지 않는다
 *    (스크롤하는 동안 단추가 본문을 따라 뛰지 않게).
 *  - 멈춘 뒤(REST_DELAY): 본문 조작 요소(입력 칸·글 칸 크기 조절 모서리·단추·링크)도 피한 자리로 옮긴다 — 좁은 화면에서
 *    오른쪽 끝의 조작 요소를 가리지 않게. 화면 아래쪽 절반에 빈자리가 없으면 오른쪽 끝으로 민다(`tucked`). */
function useSpot(ref: React.RefObject<HTMLElement | null>): RestSpot {
  const [spot, setSpot] = React.useState<RestSpot>({ bottom: BASE_GAP, tucked: false });
  React.useEffect(() => {
    let frame = 0;
    let timer = 0;
    let rest: RestSpot = { bottom: BASE_GAP, tucked: false };
    const update = (next: RestSpot) =>
      setSpot((now) => (now.bottom === next.bottom && now.tucked === next.tucked ? now : next));
    // 세로줄은 밀려나기 전 자리(레이아웃 위치)로 — 밀린 단추의 화면 위치가 아니라
    const columns = (el: HTMLElement) => {
      const width = el.offsetWidth;
      const x = width > 0 ? el.offsetLeft + width / 2 : document.documentElement.clientWidth - 32;
      const cols = width > 0 ? [el.offsetLeft + 2, x, el.offsetLeft + width - 2] : [x];
      return { x, cols };
    };
    const measure = () => {
      frame = 0;
      const el = ref.current;
      if (!el || modalOpen()) return; // 대화상자가 떠 있는 동안은 뒤 화면을 짚지 않는다(닫히면 다시 잰다)
      update({ bottom: Math.max(clearBottom(el, columns(el).x), rest.bottom), tucked: rest.tucked });
    };
    const settle = () => {
      timer = 0;
      const el = ref.current;
      if (!el || modalOpen()) return;
      const { x, cols } = columns(el);
      rest = restSpot(el, x, cols);
      update(rest);
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(measure);
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(settle, REST_DELAY);
    };
    schedule();
    window.addEventListener("scroll", schedule, { passive: true, capture: true });
    window.addEventListener("resize", schedule);
    const watcher = typeof MutationObserver === "function" ? new MutationObserver(schedule) : null;
    watcher?.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "style", "open"] });
    watcher?.observe(document.documentElement, { attributes: true, attributeFilter: ["style"] }); // --stepnav-h
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      if (timer) window.clearTimeout(timer);
      window.removeEventListener("scroll", schedule, { capture: true });
      window.removeEventListener("resize", schedule);
      watcher?.disconnect();
    };
  }, [ref]);
  return spot;
}

/** 밀려난 단추 — 오른쪽 끝에서 이만큼(px)만 보인다(본문 여백 16px 안) */
export const TUCK_VISIBLE = 10;

export default function FeedbackButton() {
  const ref = React.useRef<HTMLButtonElement>(null);
  const spot = useSpot(ref);
  const [focused, setFocused] = React.useState(false); // 키보드로 오면 밀려나 있어도 다 보인다
  const tucked = spot.tucked && !focused;
  const { pathname } = useLocation();
  const registry = useRegistry();
  const features = useServerFeatures();
  const requireLogin = useRequireLogin();
  const [opened, setOpened] = React.useState(false); // 한 번이라도 열었다(대화상자를 받아 둔다)
  const [open, setOpen] = React.useState(false);
  const [where, setWhere] = React.useState({ screen: "", path: "/" });

  // 지금 화면을 연 순간의 것으로 고정한다(대화상자를 연 채 화면이 바뀌어도 보낼 위치는 그대로)
  const here = React.useRef({ pathname, registry, features });
  here.current = { pathname, registry, features };
  const show = React.useCallback(() => {
    const now = here.current;
    setWhere({ screen: screenNameFor(now.pathname, now.registry, now.features), path: pathForReport(now.pathname) });
    setOpened(true);
    setOpen(true);
  }, []);
  const ask = React.useCallback(() => requireLogin(show), [requireLogin, show]);
  React.useEffect(() => onOpenFeedback(ask), [ask]);

  return (
    <>
      <button
        ref={ref}
        type="button"
        onClick={ask}
        aria-label={BUTTON_LABEL}
        title="오류·건의 보내기"
        data-testid="feedback-button"
        data-tucked={tucked ? "true" : undefined}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        style={{
          bottom: spot.bottom,
          // 오른쪽 여백(right-3·sm:right-4)을 지나 단추 폭만큼 밀고, 끝의 TUCK_VISIBLE px 만 남긴다
          transform: tucked ? `translateX(calc(100% + var(--fab-right) - ${TUCK_VISIBLE}px))` : undefined,
        }}
        className={cn(
          "fixed right-3 z-30 inline-flex size-10 items-center justify-center gap-1.5 rounded-full border bg-card text-sm font-semibold text-foreground shadow-pop transition-[bottom,transform,background-color] duration-150 [--fab-right:0.75rem] sm:[--fab-right:1rem]",
          "hover:bg-accent",
          "sm:right-4 sm:h-9 sm:w-auto sm:px-3 print:hidden",
        )}
      >
        <MessageSquareWarning className="size-4 shrink-0" aria-hidden="true" />
        <span className="hidden sm:inline" aria-hidden="true">
          {BUTTON_LABEL}
        </span>
      </button>
      {opened && (
        <React.Suspense fallback={null}>
          <FeedbackDialog open={open} onClose={() => setOpen(false)} screen={where.screen} path={where.path} />
        </React.Suspense>
      )}
    </>
  );
}
