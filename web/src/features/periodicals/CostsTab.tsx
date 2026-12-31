/** 관리자 화면의 "정기 보고서 비용" 탭(ADR 0153) — 호마다 실제로 든 AI 비용과 이번 달(한국 시간) 합계. 셈은 서버가 한다. */
import { Link } from "react-router";
import { ProblemBanner } from "@/components/ProblemBanner";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { useCosts } from "./api";
import { usd } from "./model";

const unknown = (n: number) => n > 0 && <span className="block text-xs text-muted-foreground">값을 모르는 {n}건은 뺌</span>;

export default function CostsTab() {
  const { data, error, refetch } = useCosts();
  return (
    <section aria-labelledby="costs-title" className="space-y-4 rounded-xl border bg-card p-4 shadow-card sm:p-5">
      <h2 id="costs-title" className="text-base font-semibold">
        정기 보고서에 든 AI 비용
      </h2>
      {error ? (
        <ProblemBanner error={error} onRetry={() => void refetch()} />
      ) : !data ? (
        <SkeletonBlock lines={4} />
      ) : (
        <>
          <dl className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg border bg-background p-3">
              <dt className="text-sm text-muted-foreground">이번 달({data.month}) 합계</dt>
              <dd className="mt-1 text-2xl font-semibold tabular-nums">
                {usd(data.month_usd)}
                {unknown(data.month_unpriced)}
              </dd>
            </div>
            {data.before_usd > 0 && (
              <div className="rounded-lg border bg-background p-3">
                <dt className="text-sm text-muted-foreground">기록 전 비용</dt>
                <dd className="mt-1 text-2xl font-semibold tabular-nums">{usd(data.before_usd)}</dd>
              </div>
            )}
          </dl>
          {data.before_note && <p className="text-sm">{data.before_note}</p>}
          {data.unread > 0 && <p className="text-sm font-semibold text-destructive">비용 기록 {data.unread}줄을 읽지 못해 합계에서 빠졌습니다.</p>}
          {data.issues.length ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <caption className="sr-only">호마다 든 AI 비용</caption>
                <thead className="text-left text-muted-foreground">
                  <tr>
                    <th scope="col" className="py-1.5 pr-3 font-medium">호</th>
                    <th scope="col" className="py-1.5 pr-3 text-right font-medium">든 비용</th>
                    <th scope="col" className="py-1.5 font-medium">어디에 썼는가</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {data.issues.map((r) => (
                    <tr key={r.issue}>
                      <th scope="row" className="py-2 pr-3 text-left align-top font-normal">
                        {r.exists ? (
                          <Link to={`/trends/periodicals/${r.issue}`} className="font-medium text-primary underline underline-offset-4">
                            {r.kind_label} {r.label}
                          </Link>
                        ) : (
                          `${r.kind_label} ${r.label} (만들지 않음)`
                        )}
                      </th>
                      <td className={cn("py-2 pr-3 text-right align-top tabular-nums", r.high && "font-semibold text-destructive")}>
                        {usd(r.usd)}
                        {unknown(r.unpriced)}
                      </td>
                      <td className="min-w-48 py-2 align-top text-muted-foreground">
                        {[...r.by_kind.filter((k) => k.usd > 0).map((k) => `${k.label} ${usd(k.usd)}`), ...(r.before_usd > 0 ? [`기록 전 ${usd(r.before_usd)}`] : [])].join(" · ")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm">아직 든 비용이 없습니다.</p>
          )}
          <p className="text-sm text-muted-foreground">
            한 호의 상한은 {usd(data.cap_usd)}이고, {usd(data.notice_usd)}를 넘으면 만드는 화면에 알립니다. 멈추거나 버린 작업의 비용도 들어 있습니다. 달은 한국 시간으로 나눕니다.
          </p>
        </>
      )}
    </section>
  );
}
