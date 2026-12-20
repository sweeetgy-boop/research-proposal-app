/** 연구계획서 화면 공용 조각 (ADR 0095) */
import { Link } from "react-router";
import { ArrowLeft } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";

export const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
export const th = "border-b px-2 py-2 text-left text-xs font-semibold text-muted-foreground";
export const td = "border-b px-2 py-2 align-top text-sm";

export function BackLink({ projectId }: { projectId?: string | null }) {
  if (!projectId) return null;
  return (
    <Link
      to={`/projects/${projectId}`}
      className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline"
    >
      <ArrowLeft className="size-4" aria-hidden="true" />
      과제 폴더
    </Link>
  );
}

export function NoticeList({ items, testId }: { items: string[]; testId: string }) {
  if (!items.length) return null;
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground" data-testid={testId}>
      {items.map((n, i) => (
        <UntrustedText key={i} as="li" text={n} />
      ))}
    </ul>
  );
}
