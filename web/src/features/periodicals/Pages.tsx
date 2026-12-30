/** 쪽 보기 — 서버가 만든 온전한 HTML 하나를 격리해 보인다.
 *  글은 수집 자료·AI 에서 왔으므로 스크립트·양식·부모 창 접근을 모두 막는다(`sandbox`). 새 창 열기만 연다 — 출처 링크를 누를 수 있게.
 *  안쪽 높이를 잴 수 없어(다른 출처로 취급된다) 상자 안에서 스크롤한다. 폭이 좁으면 쪽이 스스로 흐르는 글이 된다. */
import * as React from "react";
import { ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** 종이 모양을 그리는 폭(쪽의 원래 크기) */
const PAPER = 1240;

export function Pages({ src, title, className }: { src: string; title: string; className?: string }) {
  const box = React.useRef<HTMLDivElement>(null);
  const [size, setSize] = React.useState({ width: 0, height: 0 });
  const [paper, setPaper] = React.useState(true);
  React.useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setSize({ width: el.clientWidth, height: el.clientHeight }));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  // 휴대전화에서는 종이를 줄이면 읽을 수 없다
  const narrow = size.width > 0 && size.width < 380;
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
        <iframe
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
