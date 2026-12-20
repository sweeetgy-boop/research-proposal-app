/** 과제 폴더의 규정 기한 패널 (ADR 0096) — 착수일·완료예정일로 셈한 기한과 근거 조항·생략 가능·덧붙임.
 *  날짜는 과제 폴더 위쪽 칸에서 고친다(이 패널은 읽기만). 날짜가 바뀌면 캐시 키가 바뀌어 새로 읽는다. */
import { Link } from "react-router";
import { Scale } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useProjectDeadlines } from "./api";
import { DeadlineNotes, DeadlineTable } from "./DeadlineTable";

export const PANEL_TITLE = "규정 기한과 근거 조항";

export default function DeadlinePanel({ project }: { project: ProjectRef }) {
  const q = useProjectDeadlines(project.id, project.started_on, project.due_on);
  const titleId = `deadline-panel-${project.id}`;
  return (
    <section className="space-y-3" aria-labelledby={titleId}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <Scale className="size-5" aria-hidden="true" />
          {PANEL_TITLE}
        </h2>
        <Link to="/deadlines#rules" className="text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline">
          기한 계산 방법
        </Link>
      </div>
      {q.isPending ? (
        <SkeletonBlock lines={3} />
      ) : q.error ? (
        <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      ) : (
        <>
          {q.data.hint && (
            <p className="rounded-lg border border-dashed px-3 py-2 text-sm" data-testid="deadline-hint">
              {q.data.hint}
            </p>
          )}
          {q.data.deadlines.length > 0 && <DeadlineTable rows={q.data.deadlines} caption={`${PANEL_TITLE} 표`} />}
          <DeadlineNotes notes={q.data.notes} />
        </>
      )}
    </section>
  );
}
