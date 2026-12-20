/** 내 과제 기한 (`/deadlines`, ADR 0096) — 끝나지 않은 내 과제들의 다가오는 규정 기한(날짜순)과 기한 계산 방법.
 *  메뉴 자리는 없다 — 과제 폴더의 동작 버튼에서 온다. 남은 날은 서버 값만 쓴다. */
import * as React from "react";
import { Link, useLocation } from "react-router";
import { CalendarClock } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useDeadlineBoard, useDeadlineRules, type DeadlineRules } from "./api";
import { DeadlineNotes, DeadlineTable } from "./DeadlineTable";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
export const BOARD_TITLE = "내 과제 기한";
export const RULES_TITLE = "기한 계산 방법";

function RulesTable({ data }: { data: DeadlineRules }) {
  const head = "px-2 py-2 text-left text-xs font-semibold text-muted-foreground";
  const cell = "block py-0.5 align-top sm:table-cell sm:px-2 sm:py-2";
  return (
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">{RULES_TITLE} 표</caption>
      <thead className="hidden border-b sm:table-header-group">
        <tr>
          <th scope="col" className={head}>
            기한
          </th>
          <th scope="col" className={head}>
            계산
          </th>
          <th scope="col" className={head}>
            근거 조항
          </th>
          <th scope="col" className={head}>
            앱의 해석
          </th>
        </tr>
      </thead>
      <tbody>
        {data.rules.map((r) => (
          <tr key={r.kind} className="block border-b py-2 last:border-b-0 sm:table-row sm:py-0">
            <th scope="row" className={`${cell} text-left font-semibold`}>
              {r.label}
            </th>
            <td className={cell}>{r.formula}</td>
            <td className={cell}>{r.basis}</td>
            <td className={`${cell} text-xs text-muted-foreground`}>{r.app_reading}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Rules() {
  const q = useDeadlineRules();
  const { hash } = useLocation();
  const ref = React.useRef<HTMLElement>(null);
  const ready = Boolean(q.data);
  React.useEffect(() => {
    if (ready && hash === "#rules") ref.current?.scrollIntoView?.({ block: "start" });
  }, [ready, hash]);
  return (
    <section id="rules" ref={ref} aria-labelledby="deadline-rules-title" className={`${card} space-y-3`}>
      <h2 id="deadline-rules-title" className="text-lg font-bold tracking-tight">
        {RULES_TITLE}
      </h2>
      {q.isPending ? (
        <SkeletonBlock lines={4} />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          <RulesTable data={q.data} />
          <DeadlineNotes notes={q.data.notes} />
        </>
      )}
    </section>
  );
}

export default function DeadlineBoard() {
  const q = useDeadlineBoard();
  return (
    <div className="space-y-4">
      <header className="space-y-1">
        <Eyebrow>DEADLINES</Eyebrow>
        <h1 className="text-2xl font-bold tracking-tight">{BOARD_TITLE}</h1>
        <p className="text-sm text-muted-foreground">끝나지 않은 과제의 다가오는 규정 기한입니다. 착수일·완료예정일은 과제 폴더에서 넣습니다.</p>
      </header>

      <section aria-labelledby="deadline-board-title" className={`${card} space-y-3`}>
        <h2 id="deadline-board-title" className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <CalendarClock className="size-5" aria-hidden="true" />
          다가오는 기한
        </h2>
        {q.isPending ? (
          <SkeletonBlock lines={5} />
        ) : q.error ? (
          <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
        ) : q.data.deadlines.length === 0 ? (
          <EmptyState
            icon={CalendarClock}
            title="다가오는 기한이 없습니다"
            description="과제 폴더에서 착수일·완료예정일을 넣으면 기한이 보입니다."
            action={
              <Link to="/projects" className={buttonVariants({ variant: "outline" })}>
                내 과제로
              </Link>
            }
          />
        ) : (
          <>
            <DeadlineTable rows={q.data.deadlines} caption="다가오는 기한 표" showProject />
            {q.data.truncated && <p className="text-xs text-muted-foreground">기한이 많아 앞의 것만 보입니다.</p>}
          </>
        )}
        {q.data && q.data.undated.length > 0 && (
          <div className="space-y-2 border-t pt-3">
            <h3 className="text-sm font-semibold">날짜를 넣으면 기한을 더 계산하는 과제</h3>
            <ul className="space-y-1 text-sm" aria-label="날짜가 모자란 과제">
              {q.data.undated.map((u) => (
                <li key={u.project_id} className="flex flex-wrap gap-x-2">
                  <Link to={`/projects/${u.project_id}`} className="break-words font-medium underline-offset-4 hover:underline focus-visible:underline">
                    {u.project_title || "제목 미정"}
                  </Link>
                  <span className="text-muted-foreground">{u.hint}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <Rules />
    </div>
  );
}
