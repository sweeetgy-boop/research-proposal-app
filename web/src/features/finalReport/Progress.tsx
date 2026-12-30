/** 쓰기의 진행 — 장마다 상태와 전체 진행률(서버의 값), 멈추기, 이어서 쓰기.
 *  쓰기는 서버에서 돈다. 화면을 닫아도 계속되고, 끊긴 작업은 사람이 눌러야 이어진다. */
import * as React from "react";
import { Play, RefreshCw, Square } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { ProgressBar } from "@/components/ui/progress-bar";
import { Ask } from "./Ask";
import { isActive, type Job, type OwnView, useJobAction, useOutline } from "./api";
import { focusSoon } from "./focus";
import { chapterState, isProposal, JOB_LABEL, type Names, RESUMABLE } from "./model";

const PROPOSAL = "새로 제안받은 목차는 아직 확정하지 않아, 앞서 확정한 목차로 씁니다.";

export function Progress({ view, names, job, error }: { view: OwnView; names: Names; job: Job | null; error: unknown }) {
  const action = useJobAction(view.doc_id);
  const [again, setAgain] = React.useState<string | null>(null);
  const proposal = isProposal(useOutline(view.doc_id, view.outline_ready && view.sources.length > 0).data);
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
      {proposal && !active && <p className="text-sm">{PROPOSAL}</p>}
      <ol className="divide-y rounded-lg border" aria-label="장마다의 상태">
        {chapters.map((c) => (
          <li key={c.id} className="space-y-2 px-3 py-2" data-testid={`chapter-${c.id}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 flex-1 basis-40 break-words text-sm font-medium">{title(c.id) || c.title}</span>
              <span className="text-xs text-muted-foreground">{chapterState(c.id, c.status, job, active)}</span>
              {!active && (
                <Button id={`again-${c.id}`} variant="ghost" size="sm" onClick={() => setAgain(c.id)} aria-label={`이 장만 쓰기 — ${title(c.id) || c.title}`}>
                  <RefreshCw aria-hidden="true" />이 장만 쓰기
                </Button>
              )}
            </div>
            {again === c.id && !active && (
              <Ask
                label="장 쓰기 확인"
                yes="쓰기"
                onYes={() => {
                  setAgain(null);
                  action.mutate({ do: "write", chapters: [c.id] });
                  focusSoon("step-write-body");
                }}
                onNo={() => {
                  setAgain(null);
                  focusSoon(`again-${c.id}`);
                }}
              >
                이 장을 새로 씁니다. 직접 고친 글과 표는 지워지지 않고 '자리를 잃은 글'에 남으며, 이전 판으로 되돌릴 수 있습니다.{" "}
                {proposal ? PROPOSAL : "확정한 목차로 씁니다."}
              </Ask>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
