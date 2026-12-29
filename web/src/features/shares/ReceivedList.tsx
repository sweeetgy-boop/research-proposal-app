/** 공유받은 문서 목록 (ADR 0103) — `/shares/received`. 제목·종류·권한·공유한 날·열린 의견 수, 공유한 사람은 "직원"으로만. */
import { Link } from "react-router";
import { Inbox } from "lucide-react";
import { useServerFeatures } from "@/app/useFeatures";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { whenText } from "@/features/notifications/model";
import { useReceived } from "./api";
import { docPath, proposalsOn } from "./model";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

export default function ReceivedList() {
  const q = useReceived();
  const proposals = proposalsOn(useServerFeatures());
  const docs = q.data?.docs ?? [];
  return (
    <div className="space-y-4">
      <header className={`${card} space-y-1`}>
        <Eyebrow>SHARED WITH ME</Eyebrow>
        <h1 className="text-2xl font-bold tracking-tight">공유받은 문서</h1>
        <p className="text-sm text-muted-foreground">동료가 나에게 공유한 {proposals ? "제안서와 작업 문서" : "작업 문서"}입니다. 본문은 읽기만 하고, '의견 쓰기'로 받은 문서에는 항목마다 의견을 남길 수 있습니다.</p>
      </header>
      {q.isPending ? (
        <SkeletonBlock lines={3} />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      ) : docs.length === 0 ? (
        <p className={`${card} flex items-center gap-2 text-sm text-muted-foreground`}>
          <Inbox className="size-4" aria-hidden="true" />
          공유받은 문서가 없습니다.
        </p>
      ) : (
        <ul className={`${card} divide-y p-0 sm:p-0`} data-testid="received-list">
          {docs.map((d) => (
            <li key={d.doc_id}>
              <Link to={docPath(d.doc_id)} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 hover:bg-accent">
                <span className="min-w-0 flex-1">
                  <UntrustedText as="span" className="block break-words font-medium" text={d.title || d.kind_label} />
                  <span className="block text-xs text-muted-foreground">
                    {d.kind_label} · {d.shared_by}이 공유 · {whenText(d.shared_at)}
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-2 text-xs">
                  <span className="rounded-full border px-2 py-0.5">{d.level_label}</span>
                  {d.open_comments > 0 && <span className="text-muted-foreground">열린 의견 {d.open_comments}건</span>}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
