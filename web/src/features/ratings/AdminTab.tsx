/** 관리자 화면의 "한 줄 평가" 탭 (ADR 0131) — 문서 종류별 합계만. 서버가 묶음(5건) 단위로만 갱신해 준다. */
import { ProblemBanner } from "@/components/ProblemBanner";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useRatingSummary } from "./api";

const th = "px-2 py-1.5 text-right font-medium";
const td = "px-2 py-1.5 text-right tabular-nums";

export default function RatingsTab() {
  const q = useRatingSummary();
  return (
    <section aria-labelledby="ratings-title" className="space-y-3 rounded-xl border bg-card p-4 shadow-card sm:p-5">
      <div>
        <h2 id="ratings-title" className="text-base font-semibold">
          한 줄 평가
        </h2>
        <p className="text-xs text-muted-foreground">
          문서를 내려받은 사람에게 문서마다 한 번 물은 답의 종류별 합계입니다. 누가 답했는지는 저장하지 않습니다.
          {q.data && ` ${q.data.update_note}`}
        </p>
      </div>
      {q.isLoading ? (
        <SkeletonBlock lines={4} />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[26rem] text-sm" data-testid="ratings-table">
            <caption className="sr-only">{q.data.question} — 문서 종류별 답</caption>
            <thead className="border-b text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-2 py-1.5 text-left font-medium">
                  문서 종류
                </th>
                {q.data.choices.map((c) => (
                  <th key={c.key} scope="col" className={th}>
                    {c.label}
                  </th>
                ))}
                <th scope="col" className={th}>
                  합계
                </th>
                <th scope="col" className={th}>
                  직접 썼다면(평균)
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {q.data.rows.map((r) => (
                <tr key={r.kind}>
                  <th scope="row" className="px-2 py-1.5 text-left font-normal">
                    {r.label}
                  </th>
                  {r.counts === null ? (
                    <td colSpan={q.data.choices.length + 2} className={`${td} text-muted-foreground`}>
                      {q.data.few_label}
                    </td>
                  ) : (
                    <>
                      {q.data.choices.map((c) => (
                        <td key={c.key} className={td}>
                          {r.counts?.[c.key] ?? 0}
                        </td>
                      ))}
                      <td className={td}>{r.total}</td>
                      <td className={td}>{r.average_hours === null ? q.data.few_label : `${r.average_hours}시간`}</td>
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
