/** 과제 폴더의 [특허 출원 완료] 표시 패널 (ADR 0104 덧붙임 — E1). 특허 문서가 있든 없든 모든 과제에 보인다.
 *  켤 때는 확인 창("출원 완료로 표시하면 홍보문에서 출원 전 주의가 사라집니다.")을 거친다. 끄기는 바로 — 주의가 다시 뜰 뿐이다. */
import * as React from "react";
import { BadgeCheck, FileWarning } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { CAUTION_NOTE, FILED_NOTE, FILING_CONFIRM, FILING_NOTE, FILING_TITLE, filingSummary, useFiling, useSetFiling } from "./filing";

export default function FilingPanel({ project }: { project: ProjectRef }) {
  const titleId = `patent-filing-${project.id}`;
  const state = useFiling(project.id);
  const save = useSetFiling(project.id);
  const [asking, setAsking] = React.useState(false);
  const now = state.data;

  const turnOn = () =>
    save.mutate(true, {
      onSettled: () => setAsking(false),
    });

  return (
    <section className="space-y-3" aria-labelledby={titleId} data-testid="patent-filing-panel">
      <div className="space-y-1">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <BadgeCheck className="size-5" aria-hidden="true" />
          {FILING_TITLE}
        </h2>
        <p className="text-sm text-muted-foreground">{FILING_NOTE}</p>
      </div>
      {state.isPending ? (
        <SkeletonBlock lines={2} />
      ) : now ? (
        <div className="space-y-3 rounded-lg border px-3 py-3">
          <p className="break-words text-sm font-medium" data-testid="patent-filing-state" aria-live="polite">
            {filingSummary(now)}
          </p>
          {now.filed ? (
            <p className="text-sm text-muted-foreground">{FILED_NOTE}</p>
          ) : (
            <p className="flex items-start gap-2 text-sm text-muted-foreground">
              <FileWarning className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <span>{CAUTION_NOTE}</span>
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {now.filed ? (
              <Button variant="outline" size="sm" disabled={save.isPending} onClick={() => save.mutate(false)}>
                출원 완료 표시 끄기
              </Button>
            ) : (
              <Button size="sm" disabled={save.isPending} onClick={() => setAsking(true)}>
                특허 출원 완료로 표시
              </Button>
            )}
          </div>
          <ProblemBanner error={save.error} />
        </div>
      ) : (
        <ProblemBanner error={state.error} onRetry={() => void state.refetch()} />
      )}
      <Dialog
        open={asking}
        onClose={() => setAsking(false)}
        title="특허 출원 완료로 표시할까요?"
        description={FILING_CONFIRM}
        footer={
          <>
            <Button variant="outline" onClick={() => setAsking(false)}>
              취소
            </Button>
            <Button disabled={save.isPending} onClick={turnOn}>
              표시하기
            </Button>
          </>
        }
      >
        <p className="text-sm">표시에는 오늘 날짜만 남습니다. 출원번호 같은 다른 값은 적지 않습니다.</p>
      </Dialog>
    </section>
  );
}
