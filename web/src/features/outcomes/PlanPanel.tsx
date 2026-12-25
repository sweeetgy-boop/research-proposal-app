/** 연구계획서 화면의 예상 성과(안) 패널 (ADR 0097) — 이 계획서 글로 받거나, 같은 과제(또는 ② 단계)에서 받은 것을 골라
 *  [기대효과·활용방안에 넣기]. 넣은 뒤 계획서 칸이 새로 읽힌다. 이 패널은 계획서 칸 묶음(<form>) 안에 그려지므로
 *  단추는 모두 type="button" 이다. */
import * as React from "react";
import type { PanelSlotProps } from "@/app/feature";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useOutcomeList, useOutcomes } from "./api";
import { OutcomesCard } from "./OutcomesCard";
import { PanelHeader, SuggestButton } from "./parts";
import { useSuggest } from "./suggest";

const ORIGIN_LABELS: Record<string, string> = { run: "제안서", plan: "연구계획서", idea: "유사과제 확인 단계" };

export default function PlanPanel({ planDocId, planVersion, projectId, dirty }: PanelSlotProps["plan"]) {
  const list = useOutcomeList(null);
  const rows = React.useMemo(
    () =>
      (list.data?.docs ?? [])
        .filter((d) => (projectId !== null && d.project_id === projectId) || (d.origin === "idea" && d.project_id !== projectId))
        .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""))
        .slice(0, 6),
    [list.data, projectId],
  );
  const [picked, setPicked] = React.useState<string | null>(null);
  // 기본 선택은 이 과제에서 받은 것만 — 과제가 다른(또는 과제 없는) ② 문서는 사람이 고를 때만
  const ownDefault = projectId !== null ? (rows.find((d) => d.project_id === projectId)?.doc_id ?? null) : null;
  const docId = picked ?? ownDefault;
  const doc = useOutcomes(docId);
  const call = useSuggest((v) => setPicked(v.doc_id));
  const view = doc.data?.outcomes;
  const selectId = React.useId();
  return (
    <section className="space-y-3" aria-labelledby="outcomes-plan-title" data-testid="plan-outcomes">
      <PanelHeader
        id="outcomes-plan-title"
        description="이 연구계획서 글에서 나올 수 있는 성과물의 이름(안)을 받거나, 앞서 받은 것 가운데 특허·논문을 골라 기대효과·활용방안 칸에 넣습니다. 고른 것만 들어갑니다."
      />
      <SuggestButton call={call} body={{ plan_doc_id: planDocId }} again={!!view} />
      {rows.length > 0 && (rows.length > 1 || ownDefault === null) && (
        <div className="space-y-1">
          <Label htmlFor={selectId}>받은 예상 성과(안)</Label>
          <select
            id={selectId}
            className="h-10 w-full rounded-md border bg-background px-2 text-sm"
            value={docId ?? ""}
            onChange={(e) => setPicked(e.target.value || null)}
          >
            {ownDefault === null && <option value="">고르지 않음 — 다른 과제·유사과제 확인 단계에서 받은 것</option>}
            {rows.map((d) => (
              <option key={d.doc_id} value={d.doc_id}>
                {`${d.project_id === projectId && projectId !== null ? "이 과제" : "다른 곳"} · ${ORIGIN_LABELS[d.origin] ?? ""}에서 받음${d.source_title ? ` (${d.source_title})` : ""} · 후보 ${d.candidates}건 · 고른 것 ${d.chosen}건`}
              </option>
            ))}
          </select>
        </div>
      )}
      {list.isPending || (docId && doc.isPending) ? (
        <SkeletonBlock lines={3} />
      ) : (
        <>
          <ProblemBanner error={list.error ?? doc.error} />
          {view && <OutcomesCard view={view} planTarget={{ planDocId, planVersion, dirty }} />}
        </>
      )}
    </section>
  );
}
