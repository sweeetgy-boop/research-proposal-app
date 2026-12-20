/** 특허 문서 화면 공용 조각 (ADR 0104) — "변리사 검토용 초안" 표시, 세 단계 표시. */
import { Link } from "react-router";
import { Check, ShieldAlert } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";
import type { PatentKind } from "./api";
import { PATENT_KINDS, REVIEW_BANNER, STEP_LABELS } from "./model";

export const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

/** 모든 특허 문서 화면의 첫 줄 — 출원 서류로 바로 쓰지 않는다 */
export function ReviewBanner({ text = REVIEW_BANNER }: { text?: string }) {
  return (
    <p
      role="note"
      data-testid="review-banner"
      className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm font-semibold text-warning"
    >
      <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}

/** 조사서 → 신고서 → 명세서·청구항. 만든 문서는 링크 */
export function StepBar({ current, chain }: { current: PatentKind; chain: Record<PatentKind, string | null> }) {
  const at = PATENT_KINDS.indexOf(current);
  return (
    <nav aria-label="특허 문서 단계" className="overflow-x-auto">
      <ol className="flex min-w-max items-center gap-1 text-xs sm:gap-2 sm:text-sm">
        {PATENT_KINDS.map((kind, i) => {
          const id = chain[kind];
          const label = `${i + 1}. ${STEP_LABELS[kind]}`;
          const pill = cn(
            "inline-flex min-h-9 items-center gap-1 rounded-full border px-3 py-1",
            kind === current ? "border-primary bg-primary text-primary-foreground" : id ? "bg-card" : "text-muted-foreground",
          );
          return (
            <li key={kind} className="flex items-center gap-1 sm:gap-2">
              {i > 0 && <span aria-hidden="true">→</span>}
              {id && kind !== current ? (
                <Link to={`/patents/${id}`} className={cn(pill, "hover:underline")}>
                  {i < at && <Check className="size-3.5" aria-hidden="true" />}
                  {label}
                </Link>
              ) : (
                <span className={pill} aria-current={kind === current ? "step" : undefined}>
                  {label}
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function NoticeList({ items, testId }: { items: (string | null | undefined)[]; testId: string }) {
  const shown = items.filter((x): x is string => !!x);
  if (!shown.length) return null;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground" data-testid={testId}>
      {shown.map((n, i) => (
        <UntrustedText key={i} as="li" text={n} />
      ))}
    </ul>
  );
}
