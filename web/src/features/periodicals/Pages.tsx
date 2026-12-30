/** 쪽 보기 — 서버가 만든 온전한 HTML 하나를 격리해 보인다.
 *  글은 수집 자료·AI 에서 왔으므로 스크립트·양식·부모 창 접근을 모두 막는다(`sandbox`). 새 창 열기만 연다 — 출처 링크를 누를 수 있게.
 *  안쪽 높이를 잴 수 없어(다른 출처로 취급된다) 상자 안에서 스크롤한다. 폭이 좁으면 쪽이 스스로 흐르는 글이 된다. */
import * as React from "react";
import { ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** 종이 모양을 그리는 폭(쪽의 원래 크기) */
const PAPER = 1240;
/** 종이에서 읽는 글(출처·주) 가운데 작은 것의 크기와, 화면에서 9pt 로 보이는 크기 */
const SMALL = 20;
const NINE_PT = 12;
/** 이보다 좁은 화면(휴대전화, 세워 든 작은 태블릿)은 늘 이어 읽는다 */
const NARROW = 768;
const WIDE = 1024;
const watchWindow = (f: () => void) => {
  window.addEventListener("resize", f);
  return () => window.removeEventListener("resize", f);
};

export function Pages({ src, title, className, beside = false }: { src: string; title: string; className?: string; /** 고치는 칸 옆에서 자리와 모양을 본다 — 넓은 화면에서는 작아도 종이 모양 */ beside?: boolean }) {
  const box = React.useRef<HTMLDivElement>(null);
  const [size, setSize] = React.useState({ width: 0, height: 0 });
  const screen = React.useSyncExternalStore(watchWindow, () => window.innerWidth);
  /** 사람이 고른 것 — 고르기 전에는 글자가 9pt 보다 작아지지 않을 때만 종이 모양 */
  const [chosen, setPaper] = React.useState<boolean | null>(null);
  React.useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const narrow = screen < NARROW;
  const paper = chosen ?? ((beside && screen >= WIDE) || (size.width * SMALL) / PAPER >= NINE_PT);
  const scale = paper && !narrow && size.width ? size.width / PAPER : 0;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {narrow ? (
          <span />
        ) : (
          <div role="group" aria-label="보는 방법" className="flex gap-1">
            {[true, false].map((p) => (
              <Button key={String(p)} size="sm" variant={paper === p ? "secondary" : "ghost"} aria-pressed={paper === p} onClick={() => setPaper(p)}>
                {p ? "종이 모양" : "이어 읽기"}
              </Button>
            ))}
          </div>
        )}
        <a href={src} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-9 items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline">
          <ExternalLink className="size-4" aria-hidden="true" />새 창에서 크게 보기
        </a>
      </div>
      <div ref={box} className={cn("h-[80dvh] overflow-hidden rounded-lg border bg-white", className)}>
        {/* 주소가 바뀌면 새 틀로 — 같은 틀의 주소를 바꾸면 방문 기록에 칸이 쌓여, 떠날 때 묻는 장치(useLeaveGuard)의 뒤로 가기가 엉뚱한 칸을 뺀다 */}
        <iframe
          key={src}
          src={src}
          title={title}
          sandbox="allow-popups allow-popups-to-escape-sandbox"
          referrerPolicy="no-referrer"
          className="block border-0"
          style={scale ? { width: PAPER, height: size.height / scale, transform: `scale(${scale})`, transformOrigin: "0 0" } : { width: "100%", height: "100%" }}
        />
      </div>
    </div>
  );
}
