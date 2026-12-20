/** 관리자 화면의 "사용 실적" 탭 (ADR 0101) — 기간별 사용자 수·문서 종류별 작성 건수·기능별 사용 건수·오류·건의 건수.
 *  건수만 보인다(사람별 내용·제목 없음 — 서버가 주지 않는다). 날짜 칸은 치는 동안 조회하지 않고 [조회] 때만 묻는다.
 *  막대는 새 의존성 없이 CSS 로 그리고, 같은 숫자를 아래 표로도 보인다. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { cn } from "@/lib/utils";
import { useUsage, type UsageGroup, type UsageQuery, type UsageReport } from "./api";
import { FEATURE_NOTES, NO_FEEDBACK, NO_WORK_DOCS, PRIVACY_NOTE } from "./text";
import { GROUP_LABEL, barPercents, bucketLabel, countText, crossesYear, lastDays, madeIn, periodProblem, workDocTotal } from "./model";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
const PRESETS = [7, 30, 90, 365] as const;

function Stat({ label, value, sub, testId }: { label: string; value: string; sub?: string; testId: string }) {
  return (
    <div className="rounded-lg border bg-background p-3" data-testid={testId}>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {sub ? <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p> : null}
    </div>
  );
}

function Summary({ report }: { report: UsageReport }) {
  const docs = workDocTotal(report);
  const fb = report.feedback;
  const u = report.users;
  const who = [`직원 ${u.staff}`, `공용 계정 ${u.guest}`, ...(u.admin ? [`관리자 ${u.admin}`] : [])].join(" · ");
  return (
    <div className="grid grid-cols-2 gap-2 lg:grid-cols-4" aria-label="요약">
      <Stat testId="usage-users" label="사용자 수" value={countText(u.total)} sub={who} />
      <Stat testId="usage-proposals" label="새 제안서" value={countText(report.proposals.created)} sub={`마무리 ${report.proposals.finalized}`} />
      <Stat testId="usage-docs" label="작업 문서" value={countText(docs)} sub={docs === null ? "과제 폴더 꺼짐" : undefined} />
      <Stat testId="usage-feedback" label="오류·건의" value={fb ? countText(fb.bug + fb.idea) : "—"} sub={fb ? `오류 ${fb.bug} · 건의 ${fb.idea}` : "기능 꺼짐"} />
    </div>
  );
}

/** 칸별 작성 건수(제안서 + 작업 문서) 막대 — 한 계열, 표 보기는 아래 "기간별" 표 */
function Bars({ report }: { report: UsageReport }) {
  const rows = report.series;
  const heights = barPercents(rows);
  const [hot, setHot] = React.useState<number | null>(null);
  const group = report.period.group;
  const year = crossesYear(report.period);
  const total = rows.reduce((n, r) => n + madeIn(r), 0);
  const readout = (i: number) => {
    const r = rows[i]!;
    const docs = r.documents === null ? "" : ` · 작업 문서 ${r.documents}`;
    return `${bucketLabel(r, group, year)} — 제안서 ${r.proposals}${docs} · 사용자 ${r.users}`;
  };
  return (
    <figure className="space-y-2">
      <figcaption className="text-sm font-medium">
        {GROUP_LABEL[group]}별 작성 건수 <span className="text-xs font-normal text-muted-foreground">(제안서{report.work_docs ? " + 작업 문서" : ""}, 모두 {total}건)</span>
      </figcaption>
      <div
        role="img"
        aria-label={`${GROUP_LABEL[group]}별 작성 건수 막대 — 모두 ${total}건, 칸 ${rows.length}개. 숫자는 아래 표에 있습니다.`}
        className={cn("flex h-32 items-end border-b border-border", rows.length <= 60 ? "gap-[2px]" : "gap-0")}
        onMouseLeave={() => setHot(null)}
        data-testid="usage-bars"
      >
        {rows.map((r, i) => (
          <div key={r.start} className="flex h-full min-w-0 flex-1 items-end" onMouseEnter={() => setHot(i)} title={readout(i)}>
            <div
              className={cn("w-full rounded-t-[4px] bg-primary", hot === i && "opacity-80")}
              style={{ height: `${heights[i]}%`, minHeight: madeIn(r) > 0 ? 2 : 0 }}
              data-testid="usage-bar"
            />
          </div>
        ))}
      </div>
      <p className="min-h-4 text-xs text-muted-foreground" aria-hidden="true">
        {hot === null ? `${bucketLabel(rows[0]!, group, year)} ~ ${bucketLabel(rows[rows.length - 1]!, group, year)}` : readout(hot)}
      </p>
    </figure>
  );
}

function CountTable({ title, rows, testId, notes = [] }: { title: string; rows: { key: string; label: string; count: number | null }[]; testId: string; notes?: string[] }) {
  return (
    <section className="min-w-0">
      <h3 className="text-sm font-semibold">{title}</h3>
      <table className="mt-2 w-full text-sm" data-testid={testId}>
        <thead className="sr-only">
          <tr>
            <th scope="col">항목</th>
            <th scope="col">건수</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                {r.label}
              </th>
              <td className={cn("py-1.5 text-right tabular-nums", (r.count ?? 0) === 0 && "text-muted-foreground")}>{countText(r.count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {notes.length > 0 ? (
        <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground" data-testid={`${testId}-notes`}>
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

function SeriesTable({ report }: { report: UsageReport }) {
  const group = report.period.group;
  const year = crossesYear(report.period);
  return (
    <section className="min-w-0">
      <h3 className="text-sm font-semibold">기간별</h3>
      <div className="mt-2 max-h-80 overflow-auto rounded-md border">
        <table className="w-full text-sm" data-testid="usage-series">
          <thead className="sticky top-0 bg-card text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="px-2 py-1.5 text-left font-medium">
                {GROUP_LABEL[group]}
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-medium">
                사용자
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-medium">
                제안서
              </th>
              <th scope="col" className="px-2 py-1.5 text-right font-medium">
                작업 문서
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {report.series.map((r) => (
              <tr key={r.start}>
                <th scope="row" className="whitespace-nowrap px-2 py-1 text-left font-normal">
                  {bucketLabel(r, group, year)}
                </th>
                <td className="px-2 py-1 text-right tabular-nums">{countText(r.users)}</td>
                <td className="px-2 py-1 text-right tabular-nums">{countText(r.proposals)}</td>
                <td className="px-2 py-1 text-right tabular-nums">{countText(r.documents)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Report({ report }: { report: UsageReport }) {
  const features = report.features.map((f) => ({ key: f.feature, label: f.label, count: f.count }));
  const documents = report.documents.map((d) => ({ key: d.kind, label: d.label, count: d.count }));
  const notes = [!report.work_docs && NO_WORK_DOCS, report.feedback === null && NO_FEEDBACK].filter(Boolean) as string[];
  return (
    <div className="mt-4 space-y-5" data-testid="usage-report">
      <p className="text-sm text-muted-foreground" data-testid="usage-period">
        {report.period.since} ~ {report.period.until} ({report.period.days}일, {GROUP_LABEL[report.period.group]} 단위
        {report.include_test ? ", 시험 계정 포함" : ""})
      </p>
      <Summary report={report} />
      {notes.map((n) => (
        <p key={n} className="text-xs text-muted-foreground">
          {n}
        </p>
      ))}
      <Bars report={report} />
      <div className="grid gap-5 md:grid-cols-2">
        <CountTable
          title="기능별 사용 건수"
          rows={features}
          testId="usage-features"
          notes={["'—' 은 셀 수 없는 칸입니다(기록이 없거나 기능이 꺼져 있음).", ...FEATURE_NOTES.filter((n) => report.features.some((f) => f.feature === n.feature)).map((n) => n.text)]}
        />
        <CountTable title="문서 종류별 작성 건수" rows={documents} testId="usage-documents" />
      </div>
      <SeriesTable report={report} />
    </div>
  );
}

export default function UsageTab() {
  const [applied, setApplied] = React.useState<UsageQuery>({});
  const [since, setSince] = React.useState("");
  const [until, setUntil] = React.useState("");
  // 사람이 고르기 전에는 서버 기본 묶음(첫 응답의 묶음 = 설정 default_group)을 보인다
  const [pickedGroup, setGroup] = React.useState<UsageGroup | null>(null);
  const [includeTest, setIncludeTest] = React.useState(false);
  const [problem, setProblem] = React.useState<string | null>(null);
  const q = useUsage(applied);

  // 첫 응답(서버 기본 기간)으로 빈 칸을 채운다 — 사람이 친 값은 덮지 않는다
  const period = q.data?.period;
  const group: UsageGroup = pickedGroup ?? period?.group ?? "day";
  React.useEffect(() => {
    if (!period) return;
    setSince((v) => v || period.since);
    setUntil((v) => v || period.until);
  }, [period]);

  const run = (next: UsageQuery) => {
    const found = periodProblem(next.since ?? "", next.until ?? "");
    setProblem(found);
    if (!found) setApplied(next);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run({ since, until, group, includeTest });
  };
  const preset = (days: number) => {
    const range = lastDays(days);
    setSince(range.since);
    setUntil(range.until);
    run({ ...range, group, includeTest });
  };

  return (
    <section aria-labelledby="usage-title" className={card}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="usage-title" className="text-base font-semibold">
          사용 실적
        </h2>
        <p className="text-xs text-muted-foreground">{PRIVACY_NOTE}</p>
      </div>
      <form onSubmit={submit} className="mt-3 space-y-3" aria-label="기간 고르기">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-[1fr_1fr_8rem_auto] sm:items-end">
          <div className="space-y-1">
            <Label htmlFor="usage-since">시작일</Label>
            <Input id="usage-since" type="date" value={since} onChange={(e) => setSince(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="usage-until">끝일</Label>
            <Input id="usage-until" type="date" value={until} onChange={(e) => setUntil(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="usage-group">묶음</Label>
            <Select id="usage-group" value={group} onChange={(e) => setGroup(e.target.value as UsageGroup)}>
              <option value="day">일</option>
              <option value="week">주</option>
              <option value="month">월</option>
            </Select>
          </div>
          <Button type="submit" className="self-end" disabled={q.isFetching}>
            조회
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div role="group" aria-label="최근 기간 바로 보기" className="flex flex-wrap gap-1.5">
            {PRESETS.map((d) => (
              <Button key={d} type="button" size="sm" variant="ghost" onClick={() => preset(d)}>
                최근 {d === 365 ? "1년" : `${d}일`}
              </Button>
            ))}
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Checkbox checked={includeTest} onChange={(e) => setIncludeTest(e.target.checked)} />
            시험 계정 포함
          </label>
        </div>
        {problem ? (
          <p role="alert" className="text-sm text-destructive" data-testid="usage-problem">
            {problem}
          </p>
        ) : null}
      </form>
      {q.isLoading ? (
        <SkeletonBlock lines={4} className="mt-4" />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => void q.refetch()} className="mt-4" />
      ) : q.data ? (
        <Report report={q.data} />
      ) : null}
    </section>
  );
}
