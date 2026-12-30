/** 쓰기의 진행 — 장마다 상태와 전체 진행률(서버의 값), 멈추기, 이어서 쓰기.
 *  쓰기는 서버에서 돈다. 화면을 닫아도 계속되고, 끊긴 작업은 사람이 눌러야 이어진다. */
import * as React from "react";
import { Play, RefreshCw, Square } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { ProgressBar } from "@/components/ui/progress-bar";
import { isActive, type Job, type OwnView, useJobAction } from "./api";
import { chapterState, JOB_LABEL, type Names, RESUMABLE } from "./model";

export function Progress({ view, names, job, error }: { view: OwnView; names: Names; job: Job | null; error: unknown }) {
  const action = useJobAction(view.doc_id);
  const [again, setAgain] = React.useState<string | null>(null);
  const active = isActive(job);
  const { chapters } = view.report;
  const resume = !!job && RESUMABLE.includes(job.status);
  const left = chapters.some((c) => c.status !== "written");
  const title = (id: string) => names.get(id)?.heading ?? "";
  if (!view.outline_ready) return <p className="text-sm text-muted-foreground">목차를 정하고 [이 목차로 쓰기]를 누르면 시작합니다.</p>;
  return (
    <div className="space-y-3">
      <ProblemBanner error={error} />
      {job && (
        <div className="space-y-2" data-testid="job">
          <p role="status" className="text-sm font-semibold">
            {JOB_LABEL[job.status]}
            {active && job.current === "around" && " — 요약문·참고문헌·부록을 정리하고 있습니다"}
            {active && title(job.current) && ` — ${title(job.current)}`}
          </p>
          <ProgressBar value={job.progress.percent} label="연구보고서 쓰기 진행률" />
          {job.message && <UntrustedText as="p" className="text-sm" text={job.message} />}
          {active && <p className="text-sm text-muted-foreground">화면을 닫아도 계속 씁니다. 나중에 다시 열면 이어서 보입니다.</p>}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {active ? (
          <Button variant="outline" disabled={action.isPending || job?.status === "stopping"} onClick={() => action.mutate({ do: "stop" })}>
            <Square aria-hidden="true" />
            멈추기
          </Button>
        ) : (
          (resume || left) && (
            <Button disabled={action.isPending} onClick={() => action.mutate(job?.kind === "numbers" && resume ? { do: "numbers" } : { do: "write" })}>
              <Play aria-hidden="true" />
              {resume ? "이어서 쓰기" : "쓰지 않은 장 쓰기"}
            </Button>
          )
        )}
      </div>
      <ProblemBanner error={action.error} />
      <ol className="divide-y rounded-lg border" aria-label="장마다의 상태">
        {chapters.map((c) => (
          <li key={c.id} className="space-y-2 px-3 py-2" data-testid={`chapter-${c.id}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 flex-1 basis-40 break-words text-sm font-medium">{title(c.id) || c.title}</span>
              <span className="text-xs text-muted-foreground">{chapterState(c.id, c.status, job, active)}</span>
              {!active && (
                <Button variant="ghost" size="sm" onClick={() => setAgain(c.id)} aria-label={`이 장만 쓰기 — ${title(c.id) || c.title}`}>
                  <RefreshCw aria-hidden="true" />이 장만 쓰기
                </Button>
              )}
            </div>
            {again === c.id && !active && (
              <div role="alertdialog" aria-label="장 쓰기 확인" className="flex flex-wrap items-center gap-2 rounded-md border border-destructive/40 p-2 text-sm">
                이 장을 새로 씁니다. 직접 고친 글과 표는 지워지지 않고 '자리를 잃은 글'에 남으며, 이전 판으로 되돌릴 수 있습니다.
                <Button
                  size="sm"
                  variant="destructive"
                  onClick={() => {
                    setAgain(null);
                    action.mutate({ do: "write", chapters: [c.id] });
                  }}
                >
                  쓰기
                </Button>
                <Button size="sm" variant="outline" onClick={() => setAgain(null)}>
                  그대로 두기
                </Button>
              </div>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
