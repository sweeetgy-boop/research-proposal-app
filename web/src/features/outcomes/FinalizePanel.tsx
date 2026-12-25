/** ⑥ 최종 마무리 화면 — 고른 예상 성과(안)로 체크할 항목 제안 (ADR 0123). 마무리 양식(<form>) 안이다.
 *  고른 것이 없으면 과제 폴더로 가는 한 줄만 보인다. 본문에 넣기는 과제 폴더에서 한다. */
import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type { PanelSlotProps } from "@/app/feature";
import { ProblemBanner } from "@/components/ProblemBanner";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { projectOfRun, outcomeKeys, useOutcomeList } from "./api";
import { latest, SHOWN_NAME } from "./model";
import { UtilizationChecks } from "./UtilizationChecks";

export default function FinalizePanel({ runId, status, utilization, utilizationSaved }: PanelSlotProps["finalize"]) {
  const project = useQuery({ queryKey: outcomeKeys.project(runId), queryFn: () => projectOfRun(runId) });
  const projectId = project.data?.project.id ?? null;
  const list = useOutcomeList(projectId, projectId !== null);
  const doc = latest(list.data?.docs.filter((d) => d.chosen > 0));
  // 위 체크 칸이 저장되거나 제안서 상태가 바뀌면(마무리·다시 열기) 제안도 새로 읽는다 — 저장된 것이 "저장 전"으로,
  // 다시 연 제안서가 "마무리한 제안서"로 남지 않게
  const qc = useQueryClient();
  const now = `${status}|${(utilizationSaved ?? []).join(",")}`;
  const seen = React.useRef(now);
  const docId = doc?.doc_id;
  React.useEffect(() => {
    if (seen.current === now) return;
    seen.current = now;
    if (docId) void qc.invalidateQueries({ queryKey: outcomeKeys.checks(docId) });
  }, [now, docId, qc]);
  return (
    <div className="space-y-3" role="group" aria-labelledby="outcomes-finalize-title">
      <h3 id="outcomes-finalize-title" className="text-base font-semibold">
        {SHOWN_NAME}
      </h3>
      <ProblemBanner error={project.error ?? list.error} />
      {project.isPending || (projectId !== null && list.isPending) ? (
        <SkeletonBlock lines={2} />
      ) : (
        <>
          {doc ? (
            <UtilizationChecks docId={doc.doc_id} target={{ run_id: runId }} onForm={utilization} />
          ) : (
            <p className="text-sm text-muted-foreground">고른 예상 성과(안)가 없습니다. 과제 폴더에서 받아 고르면 체크할 항목을 제안합니다.</p>
          )}
          {projectId && (
            <Link to={`/projects/${projectId}`} className="inline-flex min-h-10 items-center text-sm underline">
              과제 폴더에서 예상 성과(안) 보기
            </Link>
          )}
        </>
      )}
    </div>
  );
}
