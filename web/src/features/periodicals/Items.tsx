/** 소식 한 건 — 제목·매체·날짜·요약·확인된 수. 고르기 칸은 쓰는 쪽이 붙인다. */
import { ExternalLink } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import type { About, Item } from "./api";
import { factsLine, labelOf, webLink } from "./model";

export function ItemText({ item, about }: { item: Item; about: About }) {
  const url = webLink(item.url);
  const facts = factsLine(item, about);
  const field = labelOf(about.fields, item.field);
  return (
    <div className="min-w-0 space-y-1 text-sm">
      <UntrustedText as="p" className="break-words text-base font-semibold leading-snug" text={item.title} />
      <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-muted-foreground">
        <UntrustedText text={[item.outlet, item.date_label].filter(Boolean).join(" · ")} />
        {field && <Badge variant="secondary">{field}</Badge>}
        {item.origin === "entered" && <Badge>직접 넣음</Badge>}
        {item.outside && <Badge variant="warning">기간 밖</Badge>}
        {url && (
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-primary underline-offset-4 hover:underline">
            <ExternalLink className="size-3.5" aria-hidden="true" />
            원문<span className="sr-only"> — {item.title}</span>
          </a>
        )}
      </p>
      {item.summary ? <UntrustedText as="p" className="break-words leading-relaxed" text={item.summary} /> : <p className="text-muted-foreground">요약하지 못했습니다. 제목만 보고 씁니다.</p>}
      {facts && (
        <p className="break-words text-muted-foreground">
          쓸 수 있는 수: <UntrustedText text={facts} />
        </p>
      )}
      {item.also.length > 0 && (
        <p className="text-muted-foreground">
          함께 실린 곳: <UntrustedText text={item.also.map((a) => a.outlet).filter(Boolean).join(", ")} />
        </p>
      )}
    </div>
  );
}
