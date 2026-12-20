/** 모든 화면 오른쪽 아래의 [오류·건의] 단추 (ADR 0098) — 화면 틀(Layout)이 `globalButtons` 로 그린다.
 *  - 아래에 붙은 막대(단계 이동·저장·요약 막대)와 겹치지 않게 그 위로 올라간다(`clearance.ts`).
 *  - 로그인 전에 누르면 로그인 창을 띄우고, 로그인하면 이어서 대화상자를 연다.
 *  - 메뉴의 "오류·건의"도 같은 대화상자를 연다(`openBus.ts`). 대화상자는 처음 열 때 나눠 받는다. */
import * as React from "react";
import { MessageSquareWarning } from "lucide-react";
import { useLocation } from "react-router";
import { useRegistry, useServerFeatures } from "@/app/useFeatures";
import { useRequireLogin } from "@/features/auth/useRequireLogin";
import { cn } from "@/lib/utils";
import { BASE_GAP, clearBottom, modalOpen } from "./clearance";
import { onOpenFeedback } from "./openBus";
import { pathForReport, screenNameFor } from "./screenName";

const FeedbackDialog = React.lazy(() => import("./FeedbackDialog"));

export const BUTTON_LABEL = "오류·건의";

/** 단추의 아래 여백 — 스크롤·크기 바뀜·화면 바뀜(막대가 생기고 없어짐)마다 한 프레임에 한 번 다시 잰다 */
function useClearBottom(ref: React.RefObject<HTMLElement | null>): number {
  const [bottom, setBottom] = React.useState(BASE_GAP);
  React.useEffect(() => {
    let frame = 0;
    const measure = () => {
      frame = 0;
      const el = ref.current;
      if (!el || modalOpen()) return; // 대화상자가 떠 있는 동안은 뒤 화면을 짚지 않는다(닫히면 다시 잰다)
      const box = el.getBoundingClientRect();
      const x = box.width > 0 ? box.left + box.width / 2 : document.documentElement.clientWidth - 32;
      setBottom(clearBottom(el, x));
    };
    const schedule = () => {
      if (!frame) frame = window.requestAnimationFrame(measure);
    };
    schedule();
    window.addEventListener("scroll", schedule, { passive: true, capture: true });
    window.addEventListener("resize", schedule);
    const watcher = typeof MutationObserver === "function" ? new MutationObserver(schedule) : null;
    watcher?.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["class", "style", "open"] });
    watcher?.observe(document.documentElement, { attributes: true, attributeFilter: ["style"] }); // --stepnav-h
    return () => {
      if (frame) window.cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule, { capture: true });
      window.removeEventListener("resize", schedule);
      watcher?.disconnect();
    };
  }, [ref]);
  return bottom;
}

export default function FeedbackButton() {
  const ref = React.useRef<HTMLButtonElement>(null);
  const bottom = useClearBottom(ref);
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
        style={{ bottom }}
        className={cn(
          "fixed right-3 z-30 inline-flex size-10 items-center justify-center gap-1.5 rounded-full border bg-card text-sm font-semibold text-foreground shadow-pop transition-[bottom,background-color] duration-150",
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
