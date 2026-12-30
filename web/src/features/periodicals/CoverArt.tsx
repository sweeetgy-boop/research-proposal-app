/** 표지 한 장 — 그림은 위쪽을 비워 두고 제목은 앱이 흰 글자로 얹는다(찍는 표지와 같다). 종이에 찍히는 모양 그대로가 아니라 알아보기 위한 축소판이다. */
import * as React from "react";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";

interface Props {
  src: string;
  label: string;
  title: string;
  className?: string;
}

export function CoverArt({ src, label, title, className }: Props) {
  const [broken, setBroken] = React.useState(false);
  return (
    <div className={cn("relative aspect-[210/297] w-full overflow-hidden rounded-md border bg-muted", className)} style={{ containerType: "inline-size" }}>
      {!broken && <img src={src} alt="" loading="lazy" className="absolute inset-0 size-full object-cover" onError={() => setBroken(true)} />}
      <div className={cn("absolute inset-x-0 top-0 p-[7cqw]", broken ? "text-foreground" : "text-white [text-shadow:0_0_0.4em_rgb(0_0_0/0.45)]")}>
        <p className="text-[5.5cqw] font-semibold leading-tight">{label}</p>
        <UntrustedText as="p" className="mt-[2cqw] break-keep text-[12cqw] font-black leading-[1.1] tracking-tight" text={title} />
      </div>
    </div>
  );
}
