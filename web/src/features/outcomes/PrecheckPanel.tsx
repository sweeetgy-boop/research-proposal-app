/** ② 유사과제 확인 화면의 예상 성과(안) 패널 (ADR 0097) — 지금 입력(제안 글)으로 받는다. 받은 문서는 이 창(세션)에서
 *  같은 입력이면 다시 보이고, 고른 것은 그 문서에 저장된다. 연구계획서를 만든 뒤 연구계획서 화면에서 [넣기]로 반영한다. */
import * as React from "react";
import type { PanelSlotProps } from "@/app/feature";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useOutcomes } from "./api";
import { ideaSignature } from "./model";
import { OutcomesCard } from "./OutcomesCard";
import { PanelHeader, SuggestButton } from "./parts";
import { PLAN_HINT, useSuggest } from "./suggest";

function remembered(key: string): string | null {
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

export default function PrecheckPanel({ idea }: PanelSlotProps["precheck"]) {
  const key = ideaSignature(idea);
  const [docId, setDocId] = React.useState<string | null>(() => remembered(key));
  React.useEffect(() => setDocId(remembered(key)), [key]);
  const doc = useOutcomes(docId);
  const call = useSuggest((v) => {
    try {
      window.sessionStorage.setItem(key, v.doc_id);
    } catch {
      /* 저장소를 못 쓰면 이 화면에서만 보인다 */
    }
    setDocId(v.doc_id);
  });
  const view = doc.data?.outcomes;
  const ready = ["current_state", "root_cause", "limitation", "goal"].every((k) => String(idea[k] ?? "").trim());
  return (
    <section className="space-y-3" aria-labelledby="outcomes-precheck-title">
      <PanelHeader
        id="outcomes-precheck-title"
        description="지금 입력에서 나올 수 있는 특허명·논문명 후보(안)를 갈래마다 0~5개 추천합니다. 받기를 누를 때만 기존 특허·논문을 찾습니다."
      />
      <SuggestButton call={call} body={ready ? { idea } : null} again={!!view} />
      {docId && doc.isPending ? (
        <SkeletonBlock lines={3} />
      ) : (
        <>
          <ProblemBanner error={doc.error} />
          {view && <OutcomesCard view={view} hint={PLAN_HINT} />}
        </>
      )}
    </section>
  );
}
