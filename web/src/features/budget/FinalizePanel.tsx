/** ⑥ 최종 마무리 화면의 "예상 연구비(안)" 패널 (ADR 0117) — 두 금액, 본문에 들어간 금액, 별첨으로 붙일지 켬·끔.
 *  마무리 양식(`<form>`) 안에 그려진다 — 여기에는 form 을 두지 않고 단추는 모두 type="button".
 *  켬·끔은 바로 저장한다(표와 본문 금액은 건드리지 않는다). 문구·상태는 서버가 만든다. */
import { Link, useNavigate } from "react-router";
import { Calculator } from "lucide-react";
import type { PanelSlotProps } from "@/app/feature";
import { LockedNotice } from "@/components/LockedNotice";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button, buttonVariants } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { useOpenForRun, useRunBudget, useSetAttach, type AmountView, type BudgetBrief } from "./api";
import { DOC_LABEL, editorPath, SHOWN_NAME } from "./model";

const TITLE_ID = "budget-finalize-title";
const LEAVE_HINT = "이 화면에 적은 제안자 정보는 저장되지 않습니다 — 다른 화면에 다녀오면 다시 적어야 합니다.";

function Amount({ view, testId }: { view: AmountView; testId: string }) {
  return (
    <div className="min-w-0">
      <dt className="break-keep text-xs text-muted-foreground">{view.title}</dt>
      <dd className="break-words font-semibold tabular-nums" data-testid={testId}>
        {view.text}
      </dd>
    </div>
  );
}

function Attached({ runId, brief, status }: { runId: string; brief: BudgetBrief; status: string }) {
  const toggle = useSetAttach(runId);
  const { appendix, body } = brief;
  const warn = appendix.state === "refused" || appendix.state === "empty";
  return (
    <>
      <dl className="grid grid-cols-2 gap-2 text-sm">
        <Amount view={brief.net} testId="finalize-net" />
        <Amount view={brief.gross} testId="finalize-gross" />
      </dl>
      <p className={cn("break-words text-xs", body.state === "differs" ? "font-medium text-destructive" : "text-muted-foreground")} data-testid="finalize-body">
        {body.message}
      </p>
      <label className="flex min-h-10 items-start gap-2 text-sm">
        <Checkbox
          className="mt-0.5"
          checked={toggle.isPending ? toggle.variables.attach : brief.attach} // 누른 값을 바로 보이고, 저장하지 못하면 되돌린다
          disabled={toggle.isPending}
          onKeyDown={(e) => {
            if (e.key === "Enter") e.preventDefault(); // 마무리 양식 안이다 — Enter 가 마무리를 일으키지 않게
          }}
          onChange={(e) => toggle.mutate({ doc_id: brief.doc_id, base_version: brief.version, attach: e.target.checked })}
        />
        <span className="min-w-0">별첨으로 붙이기 — {DOC_LABEL}</span>
      </label>
      <p role="status" className={cn("break-words text-xs", warn ? "font-medium text-destructive" : "text-muted-foreground")} data-testid="finalize-appendix">
        {toggle.isPending ? "저장하는 중입니다 — 끝난 뒤에 내려받아 주십시오." : appendix.message}
        {status === "finalized" && " 이미 내려받은 파일은 바뀌지 않습니다 — 다시 내려받아야 합니다."}
      </p>
      <ProblemBanner error={toggle.error} />
      <Link to={editorPath(brief.doc_id)} className={buttonVariants({ variant: "outline", size: "sm" })}>
        <Calculator aria-hidden="true" />
        산출내역 열기
      </Link>
    </>
  );
}

export default function FinalizePanel({ runId, status }: PanelSlotProps["finalize"]) {
  const q = useRunBudget(runId);
  const open = useOpenForRun();
  const navigate = useNavigate();
  const brief = q.data?.budget ?? null;
  const locked = q.data?.locked;
  const start = async () => {
    const out = await open.mutateAsync(runId).catch(() => null);
    if (out) void navigate(editorPath(out.budget.doc_id));
  };
  return (
    <div className="space-y-3" role="group" aria-labelledby={TITLE_ID}>
      <h3 id={TITLE_ID} className="text-base font-semibold">
        {SHOWN_NAME}
      </h3>
      {q.isPending ? (
        <SkeletonBlock lines={3} />
      ) : brief ? (
        <Attached runId={runId} brief={brief} status={status} />
      ) : locked ? (
        <>
          <LockedNotice detail={locked.lock_message} />
          <p className="text-sm text-muted-foreground">마무리하면 별첨 없이 나갑니다.</p>
        </>
      ) : (
        !q.error && (
          <>
            <p className="text-sm text-muted-foreground">아직 산출내역이 없습니다 — 마무리하면 별첨 없이 나갑니다.</p>
            <Button type="button" variant="outline" size="sm" disabled={open.isPending} onClick={() => void start()}>
              <Calculator aria-hidden="true" />
              {open.isPending ? "여는 중…" : `${SHOWN_NAME} 쓰기`}
            </Button>
          </>
        )
      )}
      {!q.isPending && !q.error && !locked && <p className="text-xs text-muted-foreground">{LEAVE_HINT}</p>}
      <ProblemBanner error={q.error ?? open.error} onRetry={q.error ? () => void q.refetch() : undefined} />
    </div>
  );
}
