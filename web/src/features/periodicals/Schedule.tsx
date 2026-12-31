/** 자동으로 만드는 초안 — 종류마다 다음 시각과 지난 결과(관리자). 켜고 끄는 것은 서버 설정이다.
 *  [초안 알림 받기]는 서버가 직원에게 허락할 때만 보인다. 관리자에게는 켜지 않아도 간다. */
import { Link } from "react-router";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { cn } from "@/lib/utils";
import { useNotify, useSchedule, type Scheduled } from "./api";
import { kstTime, usd } from "./model";

function Last({ last, exists }: { last: NonNullable<Scheduled["last"]>; exists: boolean }) {
  const bad = last.result === "failed" || last.result === "cost_cap";
  const at = kstTime(last.at);
  return (
    <span className={cn("block break-words", bad && "font-semibold text-destructive")}>
      지난번:{" "}
      {exists ? (
        <Link to={`/trends/periodicals/${last.issue}`} className="font-medium text-primary underline underline-offset-4">
          {last.label}
        </Link>
      ) : (
        last.label
      )}{" "}
      — {last.result_label}
      {last.why && `. ${last.why}`}
      {at && ` (${at}${last.cost_usd > 0 ? `, AI 비용 ${usd(last.cost_usd)}` : ""})`}
    </span>
  );
}

export function Schedule({ issues }: { /** 목록에 있는 호 — 없는 호로 가는 링크를 만들지 않게 */ issues: string[] }) {
  const { data, error, refetch } = useSchedule();
  if (error) return <ProblemBanner error={error} onRetry={() => void refetch()} />;
  if (!data) return null;
  return (
    <Card role="region" aria-label="자동으로 만드는 초안" className="space-y-2 p-4 text-sm">
      <h2 className="text-base font-bold">자동으로 만드는 초안</h2>
      <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[auto_1fr]">
        {data.kinds.map((k) => (
          <div key={k.kind} className="contents">
            <dt className="font-semibold">{k.label}</dt>
            <dd className="min-w-0 space-y-1">
              <span className={cn("block", !k.enabled && "text-muted-foreground")}>{k.enabled ? `다음: ${kstTime(k.next_at) || "정해지지 않음"}` : "꺼져 있습니다"}</span>
              {k.last && <Last last={k.last} exists={issues.includes(k.last.issue)} />}
              {k.missed && (
                <span className="block break-words font-semibold text-destructive">
                  {k.missed.label} — {k.missed.text}
                </span>
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p className="text-muted-foreground">자료 찾기부터 글과 표지 주제 후보까지만 만듭니다. 그림 고르기, AI 제안 확인, 확정은 담당자가 합니다. 시각은 한국 시간입니다.</p>
    </Card>
  );
}

export function NotifyMe({ on }: { on: boolean }) {
  const notify = useNotify();
  return (
    <div className="text-sm">
      <label className="flex min-h-10 items-center gap-2">
        {/* 저장하는 동안에도 초점이 남게 disabled 로 막지 않는다 */}
        <Checkbox checked={on} aria-disabled={notify.isPending || undefined} onChange={(e) => !notify.isPending && notify.mutate(e.target.checked)} />
        초안 알림 받기 — 자동으로 만든 초안이 준비되거나 만들지 못하면 알립니다
      </label>
      <ProblemBanner error={notify.error} />
    </div>
  );
}
