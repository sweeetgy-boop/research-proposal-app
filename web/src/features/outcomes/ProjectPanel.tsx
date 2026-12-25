/** 과제 폴더의 예상 성과(안) 패널 (ADR 0097) — 연구계획서가 있으면 그 글로, 없으면 앱 제안서로 받는다.
 *  제안서의 체크 제안·본문 넣기도 여기서 한다(ADR 0123). 연구계획서가 있으면 [기대효과·활용방안에 넣기] 가 그 계획서(가장 최근 것)에 넣는다. */
import * as React from "react";
import type { ProjectRef } from "@/app/feature";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { usePlanDoc } from "@/features/plans/api";
import { useOutcomeList, useOutcomes, type SuggestBody } from "./api";
import { latest, latestPlanId, proposalRunId } from "./model";
import { OutcomesCard } from "./OutcomesCard";
import { PanelHeader, SuggestButton } from "./parts";
import { PLAN_HINT, useSuggest, WHAT_COMES } from "./suggest";

export default function ProjectPanel({ project }: { project: ProjectRef }) {
  const titleId = `outcomes-panel-${project.id}`;
  const list = useOutcomeList(project.id);
  const [picked, setPicked] = React.useState<string | null>(null);
  const docId = picked ?? latest(list.data?.docs)?.doc_id ?? null;
  const doc = useOutcomes(docId);
  const planId = latestPlanId(project);
  const plan = usePlanDoc(planId ?? "");
  const runId = proposalRunId(project);
  const body: SuggestBody | null = planId ? { plan_doc_id: planId } : runId ? { run_id: runId } : null;
  const call = useSuggest((v) => setPicked(v.doc_id));
  const view = doc.data?.outcomes;
  const target = planId && plan.data ? { planDocId: planId, planVersion: plan.data.doc.version } : null;
  return (
    <section className="space-y-3" aria-labelledby={titleId}>
      <PanelHeader
        id={titleId}
        description={`이 과제의 ${planId ? "연구계획서" : "제안서"} 글에서 나올 수 있는 ${WHAT_COMES} 받기를 누를 때만 기존 특허·논문을 찾습니다.`}
      />
      {!body && <p className="text-sm text-muted-foreground">제안서나 연구계획서가 있어야 받을 수 있습니다.</p>}
      <SuggestButton call={call} body={body} again={!!view} />
      {list.isPending || (docId && doc.isPending) ? (
        <SkeletonBlock lines={3} />
      ) : (
        <>
          <ProblemBanner error={list.error ?? doc.error} />
          {view && <OutcomesCard view={view} planTarget={target} runId={runId} hint={PLAN_HINT} />}
        </>
      )}
    </section>
  );
}
