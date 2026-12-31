/** 한 호 만들기 — 여섯 단계. 단계의 이름과 어디까지 했는지는 서버가 준다.
 *  단계 화면은 모두 붙여 두고 하나만 보인다 — 다른 단계를 보고 와도 쓰던 글이 남게. */
import * as React from "react";
import { Check, Square } from "lucide-react";
import { useBeforeLogout } from "@/auth/beforeLogout";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ProgressBar } from "@/components/ui/progress-bar";
import { useLeaveGuard } from "@/lib/useLeaveGuard";
import { cn } from "@/lib/utils";
import { isActive, pagesUrl, useContent, useFixing, useJobAction, useProgress, type About, type Job, type MakeIssue, type Problem, type StepKey } from "./api";
import { CoverStep } from "./CoverStep";
import { EditStep } from "./EditStep";
import { Files } from "./Files";
import { FindStep } from "./FindStep";
import { FixStep } from "./FixStep";
import { JOB_NAME, JOB_STATUS, anchorOf, stepOfSlot, usd } from "./model";
import { LayoutCard } from "./LayoutCard";
import { PickStep } from "./PickStep";
import { PlanStep } from "./PlanStep";
import { useDraft, type Report } from "./useDraft";
import { Link } from "react-router";

export interface StepProps {
  issue: MakeIssue;
  about: About;
  /** 도는 일이 있어 지금은 바꿀 수 없다 */
  busy: boolean;
  /** 저장하지 않은 것이 있다고 알린다 — 떠날 때 묻는다 */
  onDirty: Report;
  goTo: (step: StepKey) => void;
}

function JobBar({ issue, job }: { issue: MakeIssue; job: Job }) {
  const action = useJobAction(issue.id);
  const active = isActive(job);
  return (
    <section aria-label="진행" data-testid="job" className={cn("space-y-2 rounded-lg border p-3 text-sm", active && "border-primary/40 bg-primary-soft/40", job.status === "failed" && "border-destructive/40")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status" className="font-semibold">
          {JOB_NAME[job.kind]} — {JOB_STATUS[job.status]}
        </p>
        {active && (
          <Button size="sm" variant="outline" disabled={job.status === "stopping" || action.isPending} onClick={() => action.mutate({ do: "stop" })}>
            <Square aria-hidden="true" />
            멈추기
          </Button>
        )}
      </div>
      {active && job.total > 0 && <ProgressBar value={(100 * job.done) / job.total} label={`${JOB_NAME[job.kind]} 진행률`} />}
      {job.message && <UntrustedText as="p" text={job.message} />}
      {job.cost_usd > 0 && <p className="text-muted-foreground">이 일에 든 AI 비용 {usd(job.cost_usd)}</p>}
      {active && <p className="text-muted-foreground">화면을 닫아도 계속됩니다. 끝날 때까지 이 호의 다른 내용은 바꿀 수 없습니다.</p>}
      {!active && job.notices.length > 0 && (
        <ul className="list-disc space-y-1 pl-5" aria-label="알림">
          {job.notices.map((n, i) => (
            <UntrustedText key={i} as="li" className="break-words" text={n} />
          ))}
        </ul>
      )}
      <ProblemBanner error={action.error} />
    </section>
  );
}

function Leave({ dirty }: { dirty: boolean }) {
  const { asking, leave, stay } = useLeaveGuard(dirty);
  return (
    <Dialog
      open={asking}
      onClose={stay}
      title="이 화면을 떠나시겠습니까?"
      footer={
        <>
          <Button variant="outline" onClick={leave}>
            그래도 나가기
          </Button>
          <Button onClick={stay}>머물기</Button>
        </>
      }
    >
      <p className="text-sm">저장하지 않은 내용이 있습니다. 나가면 사라집니다.</p>
    </Dialog>
  );
}

export function Maker({ issue, about }: { issue: MakeIssue; about: About }) {
  const [step, setStep] = React.useState<StepKey>(() => {
    const now = issue.steps.find((s) => s.state === "now")?.key ?? "find";
    return now === "period" ? "find" : now;
  });
  const { job, costNotice } = useProgress(issue);
  // 확정하는 동안에도 잠근다 — 끝나면 읽기 화면으로 바뀌어 그사이 쓴 글이 갈 곳이 없다
  const fixing = useFixing(issue.id);
  const busy = isActive(job) || fixing;
  const [unsaved, setUnsaved] = React.useState<Record<string, boolean>>({});
  const saves = React.useRef(new Map<string, () => Promise<boolean>>());
  const onDirty = React.useCallback<Report>((key, dirty, save) => {
    if (dirty && save) saves.current.set(key, save);
    else saves.current.delete(key);
    setUnsaved((old) => (!!old[key] === dirty ? old : { ...old, [key]: dirty }));
  }, []);
  const put = useContent(issue.id);
  const draft = useDraft({
    issue,
    name: "text",
    stored: issue.content,
    onDirty,
    send: async (content, base_version) => {
      const out = await put.mutateAsync({ base_version, content });
      return { version: out.version, stored: out.content };
    },
  });
  const anyUnsaved = Object.values(unsaved).some(Boolean);
  // 저장한 것이 화면에 닿아 붙잡기(Leave)가 풀릴 때까지 기다린다 — 안 그러면 다 저장하고도 "지워집니다"라고 묻는다.
  // 스스로 저장할 수 없는 것(직접 넣던 자료)이 있으면 풀리지 않으니 기다리지 않는다
  const calm = React.useRef({ now: true, waiting: [] as (() => void)[] });
  React.useEffect(() => {
    calm.current.now = !anyUnsaved;
    if (!anyUnsaved) calm.current.waiting.splice(0).forEach((done) => done());
  }, [anyUnsaved]);
  useBeforeLogout(async () => {
    let done = Object.entries(unsaved).every(([key, on]) => !on || saves.current.has(key));
    for (const save of [...saves.current.values()]) done = (await save()) && done;
    if (!done) return false;
    if (!calm.current.now) await new Promise<void>((go) => calm.current.waiting.push(go));
    return true;
  });

  const goTo = (next: StepKey) => {
    setStep(next);
    requestAnimationFrame(() => document.getElementById("step-title")?.focus());
  };
  const goToProblem = (p: Pick<Problem, "slot" | "code">) => {
    setStep(stepOfSlot(p.slot, p.code, issue.items));
    requestAnimationFrame(() => {
      const el = document.getElementById(anchorOf(p.slot, p.code, issue.items)) ?? document.getElementById("step-title");
      for (let box = el?.closest("details"); box; box = box.parentElement?.closest("details")) box.setAttribute("open", "");
      el?.scrollIntoView?.({ block: "center" });
      el?.focus({ preventScroll: true });
    });
  };
  const props: StepProps = { issue, about, busy, onDirty, goTo };
  const screens: [StepKey, React.ReactNode][] = [
    ["find", <FindStep key="find" {...props} />],
    ["pick", issue.kind === "monthly" ? <PlanStep key="pick" {...props} unsavedText={draft.dirty} /> : <PickStep key="pick" {...props} unsavedText={draft.dirty} />],
    ["cover", <CoverStep key="cover" {...props} />],
    ["edit", <EditStep key="edit" {...props} draft={draft} refusal={put.error} shown={step === "edit"} />],
    ["fix", <FixStep key="fix" {...props} unsaved={anyUnsaved} goToProblem={goToProblem} />],
  ];
  const rows = issue.steps.filter((s) => s.key !== "period");
  const title = rows.find((s) => s.key === step)?.label ?? "";
  const unknown = issue.cost.unpriced_calls + issue.cost.unpriced_pictures;
  return (
    <div className="space-y-4">
      <Leave dirty={anyUnsaved} />
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          {issue.kind_label} {issue.period_label} 만들기
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {issue.scheduled && "자동으로 만든 초안 · "}
          {issue.range_label} · 지금까지 든 AI 비용 {usd(issue.cost.total_usd)}
          {unknown > 0 && ` (값을 모르는 ${unknown}건은 뺌)`}
        </p>
        {issue.published > 0 && (
          <p className="mt-1 text-sm">
            다른 사람에게는 {issue.published}판이 보입니다.{" "}
            <Link to={`?edition=${issue.published}`} className="font-medium text-primary underline underline-offset-4">
              발행한 판 보기
            </Link>
          </p>
        )}
      </div>
      {costNotice && (
        <Alert variant="warning" data-testid="cost-notice">
          <AlertDescription>{costNotice}</AlertDescription>
        </Alert>
      )}
      {/* relative — 단추 안의 sr-only 글이 이 칸 밖으로 나가 화면을 옆으로 밀지 않게 */}
      <nav aria-label="만드는 단계" className="relative overflow-x-auto">
        <ol className="flex min-w-max gap-2 pb-1">
          {rows.map((s, i) => (
            <li key={s.key}>
              <button
                type="button"
                aria-current={step === s.key ? "step" : undefined}
                onClick={() => setStep(s.key)}
                className={cn(
                  "inline-flex min-h-10 items-center gap-1.5 rounded-full border px-3 text-sm font-medium",
                  step === s.key ? "border-primary bg-primary text-primary-foreground" : s.state === "done" ? "border-transparent bg-mint text-mint-foreground" : "bg-card text-muted-foreground hover:text-foreground",
                )}
              >
                {s.state === "done" ? <Check className="size-4" aria-hidden="true" /> : <span aria-hidden="true">{i + 1}</span>}
                {s.label}
                {s.state === "done" && <span className="sr-only"> (함)</span>}
              </button>
            </li>
          ))}
        </ol>
      </nav>
      <LayoutCard issue={issue} busy={busy} unsaved={anyUnsaved} />
      {job && <JobBar issue={issue} job={job} />}
      <h2 id="step-title" tabIndex={-1} className="text-xl font-bold outline-none">
        {title}
      </h2>
      {screens.map(([key, screen]) => (
        <div key={key} hidden={step !== key} data-testid={`step-${key}`}>
          {screen}
        </div>
      ))}
      {issue.content && (
        <details className="rounded-lg border p-3">
          <summary className="min-h-8 cursor-pointer text-sm font-semibold">지금 상태로 파일 받아 보기</summary>
          <div className="space-y-2 pt-2">
            <p className="text-sm text-muted-foreground">저장한 내용으로 만든 초안입니다. 호수는 확정할 때 붙습니다.</p>
            <Files id={issue.id} edition={null} />
            <a href={pagesUrl(issue.id, { edition: null, version: issue.version })} target="_blank" rel="noopener noreferrer" className="text-sm font-medium text-primary underline underline-offset-4">
              새 창에서 쪽 보기
            </a>
          </div>
        </details>
      )}
    </div>
  );
}
