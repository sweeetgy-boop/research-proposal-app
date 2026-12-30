import * as React from "react";
import { ClipboardCheck, RefreshCw } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useRunContext } from "./useRunContext";
import { isActive, keys, useFinalReview, useStartFinalReview, useWorking } from "@/api/hooks";
import { deleteWorking, saveVersion } from "@/api/endpoints";
import { cancelFinalReview } from "@/api/endpoints-versions";
import type { EditRequest } from "@/api/types";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { useElapsed } from "@/lib/useAiCall";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { ReviewPanel } from "@/features/draft/ReviewPanel";
import { EmptyState } from "@/components/EmptyState";
import { Link } from "react-router";
import { buttonVariants } from "@/components/ui/button";
import { drawingFigures } from "@/lib/runSteps";
import { REVIEW_STALL_NOTE, reviewStalled } from "@/lib/writer";

const CAN_START = new Set(["drafted", "editing", "final_reviewed"]);

export default function FinalReview() {
  const { run } = useRunContext();
  const id = run.run_id;
  const review = useFinalReview(id, run.flow.final_reviews > 0 && !isActive(run.status));
  const start = useStartFinalReview(id);
  const reviewing = run.status === "final_reviewing";
  const blockedByWorking = run.flow.has_working;
  // 저장하지 않은 편집이 있을 때 — 여기서 바로 [저장하고 검토 요청]·[버리고 검토 요청] (2026-12-14)
  const working = useWorking(id, blockedByWorking);
  const [workingBusy, setWorkingBusy] = React.useState<"save" | "discard" | null>(null);
  const [workingError, setWorkingError] = React.useState<unknown>(null);
  // ADR 0045 — 검토는 그림까지 본다: 그림을 그리는 동안은 기다린다
  const figuresPending = drawingFigures(run);
  const canStart = CAN_START.has(run.status) && !blockedByWorking && !run.legacy && !figuresPending;
  const skipped = run.flow.draft_review_skipped === "no_review_llm";
  // 시간 제한 없음 — 기다리는 동안 경과 초와 [취소] (취소하면 검토 전 상태로, 결과·버전 없음)
  const elapsed = useElapsed(reviewing);
  const qc = useQueryClient();
  const [cancelling, setCancelling] = React.useState(false);
  const [cancelled, setCancelled] = React.useState(false);
  const [cancelError, setCancelError] = React.useState<unknown>(null);
  const cancel = async () => {
    setCancelling(true);
    setCancelError(null);
    try {
      const state = await cancelFinalReview(id);
      qc.setQueryData(keys.run(id), state);
      setCancelled(true);
    } catch (e) {
      setCancelError(e);
    } finally {
      setCancelling(false);
      void qc.invalidateQueries({ queryKey: keys.run(id) });
    }
  };

  // ⑤ 에 들어올 때 상태를 한 번 다시 읽는다 — 저장하지 않은 편집이 있는지(has_working)가 바로 맞게
  React.useEffect(() => {
    void qc.invalidateQueries({ queryKey: keys.run(id) });
  }, [id, qc]);

  const refreshAfterWorking = async () => {
    await Promise.all([qc.invalidateQueries({ queryKey: keys.working(id) }), qc.invalidateQueries({ queryKey: keys.run(id) })]);
  };
  /** 임시 편집을 새 버전으로 저장한 뒤 최종 검토를 요청한다 — 저장이 거부되면(다른 곳에서 버전이 바뀜 등) 요청하지 않는다 */
  const saveThenStart = async () => {
    const w = working.data?.working;
    if (!w) return;
    setWorkingBusy("save");
    setWorkingError(null);
    try {
      const body: EditRequest = {
        sentences: [],
        sections: w.sections.map((x) => {
          const sec = x as { section?: string; key?: string; texts?: string[]; text?: string };
          return { section: sec.section ?? sec.key ?? "", text: sec.text ?? "", texts: sec.texts ?? [], order: null };
        }),
        note: w.note || "임시 편집 저장",
        base_version: w.base_version ?? run.draft_version,
        done_annotations: [],
      };
      await saveVersion(id, body, working.data?.mark);
      await refreshAfterWorking();
      setCancelled(false);
      start.mutate();
    } catch (e) {
      setWorkingError(e);
    } finally {
      setWorkingBusy(null);
    }
  };
  /** 임시 편집을 버리고(되돌릴 수 없다) 지금 저장된 버전으로 최종 검토를 요청한다 */
  const discardThenStart = async () => {
    setWorkingBusy("discard");
    setWorkingError(null);
    try {
      await deleteWorking(id, working.data?.mark);
      await refreshAfterWorking();
      setCancelled(false);
      start.mutate();
    } catch (e) {
      setWorkingError(e);
    } finally {
      setWorkingBusy(null);
    }
  };
  const canActOnWorking = CAN_START.has(run.status) && !run.legacy && !figuresPending && !start.isPending && workingBusy === null;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">⑤ 최종 검토</h2>
          <p className="text-sm text-muted-foreground">최신 저장 버전(v{run.draft_version})을 AI가 최종 점검 관점으로 한 번 검토합니다. 이후 수정은 "최종 검토 이후 수정 n건"으로 표시됩니다.</p>
        </div>
        <Button
          onClick={() => {
            setCancelled(false);
            start.mutate();
          }}
          disabled={!canStart || start.isPending || reviewing}>
          {reviewing ? (
            <>
              <RefreshCw className="animate-spin" aria-hidden="true" /> 검토 중…
            </>
          ) : run.flow.final_reviews > 0 ? (
            <>
              <RefreshCw aria-hidden="true" /> 다시 받기 ({run.flow.final_reviews}회 받음)
            </>
          ) : (
            <>
              <ClipboardCheck aria-hidden="true" /> 최종 검토 요청
            </>
          )}
        </Button>
      </div>

      {figuresPending && (
        <p role="status" className="rounded-lg border border-dashed p-3 text-sm text-muted-foreground" data-testid="figures-pending-hint">
          그림 준비 중 — 끝나면 진행할 수 있습니다. 초안 글은 지금 고칠 수 있습니다.
        </p>
      )}

      {run.flow.stale && (
        <Alert variant="warning" role="status">
          <RefreshCw aria-hidden="true" />
          <div>
            <AlertTitle>최종 검토 이후 수정 {run.flow.stale_edits}건</AlertTitle>
            <AlertDescription>검토한 v{run.flow.final_reviewed_version} 뒤에 본문이 바뀌었습니다. 다시 받을지는 선택입니다 — 마무리는 그대로 할 수 있습니다.</AlertDescription>
          </div>
        </Alert>
      )}
      {blockedByWorking && (
        <Alert variant="info" data-testid="working-notice">
          <ClipboardCheck aria-hidden="true" />
          <div className="flex-1">
            <AlertTitle>저장하지 않은 편집이 있습니다</AlertTitle>
            <AlertDescription>
              직접 수정에서 고치던 내용이 임시로 남아 있습니다. 최종 검토는 저장된 버전을 봅니다 — 임시 편집을 새 버전으로 저장하고 검토를 받거나,
              버리고 지금 버전(v{run.draft_version})으로 검토를 받으십시오. 내용을 먼저 보려면{" "}
              <Link to={`/runs/${id}/edit`} className="underline">직접 수정</Link>에서 [불러오기] 를 누르십시오.
            </AlertDescription>
            <div className="mt-3 flex flex-wrap gap-2">
              <Button size="sm" onClick={() => void saveThenStart()} disabled={!canActOnWorking || !working.data}>
                {workingBusy === "save" ? "저장하는 중…" : "저장하고 검토 요청"}
              </Button>
              <Button size="sm" variant="outline" onClick={() => void discardThenStart()} disabled={!canActOnWorking}>
                {workingBusy === "discard" ? "버리는 중…" : "버리고 검토 요청"}
              </Button>
            </div>
            {figuresPending && <p className="mt-2 text-xs text-muted-foreground">그림 준비가 끝나면 누를 수 있습니다.</p>}
          </div>
        </Alert>
      )}
      {skipped && run.flow.final_reviews === 0 && (
        <Alert variant="info">
          <ClipboardCheck aria-hidden="true" />
          <div>
            <AlertTitle>검토 모델 키가 없습니다</AlertTitle>
            <AlertDescription>1차 검토가 건너뛰어졌습니다. 최종 검토 없이 바로 마무리할 수 있습니다.</AlertDescription>
          </div>
        </Alert>
      )}
      {reviewStalled(run.flow.review_stalled, reviewing) && (
        <Alert variant="warning" role="alert" data-testid="review-stalled">
          <RefreshCw aria-hidden="true" />
          <div className="flex-1">
            <AlertTitle>AI 응답이 늦어 최종 검토를 멈췄습니다</AlertTitle>
            <AlertDescription>{REVIEW_STALL_NOTE}</AlertDescription>
            <div className="mt-3">
              <Link to={`/runs/${id}/finalize`} className={buttonVariants({ size: "sm", variant: "outline" })}>
                검토 없이 마무리로
              </Link>
            </div>
          </div>
        </Alert>
      )}
      <ProblemBanner error={workingError ?? start.error ?? cancelError} />
      <AiCancelledNote show={cancelled && !reviewing} />

      {reviewing ? (
        <div aria-busy="true" className="space-y-2">
          <AiWaiting pending={!cancelling} elapsed={elapsed} onCancel={cancel} what="AI 최종 검토" />
          <SkeletonBlock lines={6} />
        </div>
      ) : run.flow.final_reviews === 0 ? (
        <EmptyState icon={ClipboardCheck} title="아직 최종 검토를 받지 않았습니다" description="직접 수정을 마친 뒤 요청하십시오. 결과에는 1차 대비 점수 변화가 함께 나옵니다." />
      ) : review.isPending ? (
        <SkeletonBlock lines={6} />
      ) : review.error ? (
        <ProblemBanner error={review.error} onRetry={() => review.refetch()} />
      ) : review.data ? (
        <div className="rounded-lg border bg-card p-3">
          <ReviewPanel review={review.data} title={`AI 최종 검토 ${review.data.final_round ?? ""}차 (v${review.data.draft_version})`} />
          <div className="mt-4 flex flex-wrap gap-2">
            <Link to={`/runs/${id}/edit`} className={buttonVariants({ variant: "outline" })}>의견 반영하러 가기</Link>
            <Link to={`/runs/${id}/submit-check`} className={buttonVariants()}>제출 전 점검 →</Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}
