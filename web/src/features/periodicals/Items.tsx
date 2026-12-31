/** 소식 한 건 — 제목·매체·날짜·원문·요약뿐이다. 고르기 칸과 [빼기]는 쓰는 쪽이 붙인다. */
import { ExternalLink } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import type { Item } from "./api";
import { webLink } from "./model";

export function ItemText({ item }: { item: Item }) {
  const url = webLink(item.url);
  return (
    <div className="min-w-0 space-y-1 text-sm">
      <UntrustedText as="p" className="break-words text-base font-semibold leading-snug" text={item.title} />
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-muted-foreground">
        <UntrustedText text={[item.outlet, item.date_label].filter(Boolean).join(" · ")} />
        {url && (
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline">
            <ExternalLink className="size-3.5" aria-hidden="true" />
            원문<span className="sr-only"> — {item.title}</span>
          </a>
        )}
      </p>
      {item.summary ? <UntrustedText as="p" className="break-words leading-relaxed" text={item.summary} /> : <p className="text-muted-foreground">요약하지 못했습니다. 제목만 보고 씁니다.</p>}
    </div>
  );
}
