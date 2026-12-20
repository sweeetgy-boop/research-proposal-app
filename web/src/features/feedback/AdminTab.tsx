/** 관리자 화면의 "오류·건의" 탭 (ADR 0098) — 최근 접수 목록(종류·내용·화면 이름·가린 경로·계정 종류·시각·앱 버전·상태)과
 *  상태 바꾸기(확인함·처리함). 보낸 사람은 계정 종류로만 보인다(사번·이름은 서버가 주지 않는다). 내용은 글자로만 그린다. */
import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { whenText } from "@/features/notifications/model";
import { useFeedbackList, useSetFeedbackStatus, type FeedbackRow, type FeedbackStatus } from "./api";

type Filter = FeedbackStatus | "all";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "전체" },
  { id: "new", label: "새 접수" },
  { id: "seen", label: "확인함" },
  { id: "done", label: "처리함" },
];
const STATUS_TONE: Record<FeedbackStatus, "warning" | "info" | "success"> = { new: "warning", seen: "info", done: "success" };

/** 한국 시각 "2026. 12. 20. 14:03" — 몇 분 전 표시와 함께 쓴다 */
function absoluteTime(iso: string): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  return at.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

function Row({ row }: { row: FeedbackRow }) {
  const set = useSetFeedbackStatus();
  const busy = set.isPending;
  return (
    <li className="space-y-2 py-3" data-testid="feedback-row">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={row.kind === "bug" ? "destructive" : "default"}>{row.kind_label}</Badge>
        <Badge variant={STATUS_TONE[row.status]}>{row.status_label}</Badge>
        <span className="min-w-0 break-words text-sm font-semibold">{row.screen}</span>
        <span className="ml-auto text-xs text-muted-foreground" title={absoluteTime(row.created_at)}>
          {whenText(row.created_at)}
        </span>
      </div>
      <p className="whitespace-pre-wrap break-words text-sm">{row.text}</p>
      <dl className="flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted-foreground">
        <div className="flex gap-1">
          <dt>위치</dt>
          <dd className="break-all font-mono">{row.path || "-"}</dd>
        </div>
        <div className="flex gap-1">
          <dt>계정</dt>
          <dd>{row.account_label}</dd>
        </div>
        <div className="flex gap-1">
          <dt>시각</dt>
          <dd>{absoluteTime(row.created_at)}</dd>
        </div>
        <div className="flex gap-1">
          <dt>앱 버전</dt>
          <dd className="font-mono">{row.app_version || "-"}</dd>
        </div>
      </dl>
      <div className="flex flex-wrap gap-2">
        {row.status === "new" && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => set.mutate({ id: row.id, status: "seen" })}>
            확인함으로<span className="sr-only"> — {row.screen}</span>
          </Button>
        )}
        {row.status !== "done" && (
          <Button size="sm" variant="outline" disabled={busy} onClick={() => set.mutate({ id: row.id, status: "done" })}>
            처리함으로<span className="sr-only"> — {row.screen}</span>
          </Button>
        )}
      </div>
      {set.error ? <ProblemBanner error={set.error} /> : null}
    </li>
  );
}

export default function AdminTab() {
  const [filter, setFilter] = React.useState<Filter>("all");
  const q = useFeedbackList(filter);
  const counts = q.data?.counts;
  return (
    <section aria-labelledby="feedback-admin-title" className="rounded-xl border bg-card p-4 shadow-card sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="feedback-admin-title" className="text-base font-semibold">
          오류·건의
          {counts && counts.new > 0 && <span className="ml-2 text-sm font-medium text-muted-foreground">새 접수 {counts.new}건</span>}
        </h2>
        <p className="text-xs text-muted-foreground">보낸 사람은 계정 종류로만 보입니다.</p>
      </div>
      <div role="group" aria-label="접수 상태로 거르기" className="mt-3 flex flex-wrap gap-1.5">
        {FILTERS.map((f) => {
          const n = counts ? (f.id === "all" ? counts.total : counts[f.id]) : undefined;
          return (
            <Button key={f.id} size="sm" variant={filter === f.id ? "secondary" : "ghost"} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
              {f.label}
              {n !== undefined && <span className="text-xs font-medium tabular-nums">{n}</span>}
            </Button>
          );
        })}
      </div>
      {q.isLoading ? (
        <SkeletonBlock lines={3} className="mt-3" />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => void q.refetch()} className="mt-3" />
      ) : (q.data?.items.length ?? 0) === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">{filter === "all" ? "접수된 오류·건의가 없습니다." : "이 상태의 접수가 없습니다."}</p>
      ) : (
        <ul className="mt-1 divide-y" aria-label="접수 목록">
          {q.data!.items.map((row) => (
            <Row key={row.id} row={row} />
          ))}
        </ul>
      )}
    </section>
  );
}
