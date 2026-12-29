/** 평가 기준 자가 점검 문서 보기 (ADR 0095) — 수행기준 별지 제4호서식 평가 항목 10개의 참고 점수.
 *  점수는 참고용 — 평가서의 종합 판정 점수·판정·위원 서명·보안등급 칸은 비워 둔다(서버도 비운다). */
import * as React from "react";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";
import { downloadHwpx, type PlanDocOut, type SelfEval } from "./api";
import { referenceTotal } from "./model";
import { askRating } from "@/features/ratings/ask";
import { downloadBlob } from "./download";
import { card, NoticeList, td, th } from "./parts";

export function SelfEvalView({ doc, result }: { doc: PlanDocOut; result: SelfEval }) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const download = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await downloadHwpx(doc.id);
      downloadBlob(out.blob, out.filename);
      askRating({ source: "doc", id: doc.id });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-4">
      <NoticeList items={result.notices} testId="eval-notices" />
      <section aria-labelledby="eval-table-title" className={cn(card, "space-y-3")}>
        <h2 id="eval-table-title" className="flex flex-wrap items-center gap-2 text-base font-semibold">
          평가 항목별 점수
          <span className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-semibold text-primary-soft-foreground">
            참고
          </span>
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[20rem] border-collapse" data-testid="eval-table">
            <thead>
              <tr>
                <th className={th}>평가 항목</th>
                <th className={cn(th, "whitespace-nowrap")}>참고 점수</th>
                <th className={th}>근거·보완 권고</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map((row) => (
                <tr key={row.key}>
                  <td className={td}>{row.label}</td>
                  <td className={cn(td, "whitespace-nowrap tabular-nums")}>
                    {row.score === null ? "빈칸" : `참고 ${row.score} / ${row.points}`}
                  </td>
                  <td className={td}>
                    {row.reason && <UntrustedText as="p" text={row.reason} />}
                    {row.basis_titles.length > 0 && (
                      <p className="text-xs text-muted-foreground">근거: {row.basis_titles.join(" · ")}</p>
                    )}
                    {row.advice.map((a, i) => (
                      <UntrustedText key={i} as="p" className="text-sm text-muted-foreground" text={`보완: ${a}`} />
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-sm font-semibold" data-testid="eval-total">
          {referenceTotal(result.reference_total, result.scored, result.rows.length)}
        </p>
        <p className="text-xs text-muted-foreground">참고: {result.selection_note}</p>
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm" data-testid="eval-blank">
          평가서의 종합 판정 점수·판정·위원 서명·보안등급 칸은 비워 둡니다 — 앱이 정하지 않습니다.
        </p>
        <ProblemBanner error={error} />
        <Button type="button" variant="outline" disabled={busy} onClick={() => void download()}>
          <Download aria-hidden="true" />
          {busy ? "만드는 중…" : "한글 파일 내려받기"}
        </Button>
      </section>
    </div>
  );
}
