/** 평가 기준으로 자가 점검 — `/plans/:docId/self-eval`(docId = 연구계획서). 누르면 AI 가 한 번 돈다:
 *  수행기준 별지 제4호서식 평가 항목 10개의 참고 점수·근거·보완 권고. 확정 점수·판정·서명 칸은 비워 둔다. */
import { useNavigate, useParams } from "react-router";
import { ClipboardCheck } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { cn } from "@/lib/utils";
import { usePlanDoc, useStartSelfEval } from "./api";
import { BackLink, card } from "./parts";

export default function SelfEvalStart() {
  const { docId = "" } = useParams();
  const plan = usePlanDoc(docId);
  const start = useStartSelfEval();
  const navigate = useNavigate();
  const doc = plan.data?.doc;
  useCrumbTitle(doc?.title ?? "");
  return (
    <div className="space-y-4">
      <BackLink projectId={doc?.project?.id} />
      <section className={cn(card, "space-y-3")} aria-labelledby="self-eval-start-title">
        <Eyebrow>SELF EVALUATION</Eyebrow>
        <h1 id="self-eval-start-title" className="text-2xl font-bold tracking-tight">
          평가 기준으로 자가 점검
        </h1>
        {doc && <p className="break-words text-sm font-medium">{doc.title}</p>}
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>연구개발과제 평가서(수행기준 별지 제4호서식)의 평가 항목 10개마다 AI가 참고 점수를 냅니다.</li>
          <li>점수는 참고용입니다. 평가서의 종합 판정·판정·위원 서명·보안등급 칸은 비워 둡니다.</li>
          <li>근거가 된 연구계획서 칸이 비어 있으면 점수를 내지 않습니다.</li>
        </ul>
        <ProblemBanner error={plan.error} />
        <Button
          type="button"
          disabled={start.pending || !doc}
          onClick={() =>
            void start.run(docId).then((out) => out && navigate(`/plans/${out.doc.doc_id}`, { replace: true }))
          }
        >
          <ClipboardCheck aria-hidden="true" />
          {start.pending ? "점검하는 중…" : "점검 시작"}
        </Button>
        <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="자가 점검" />
        <AiCancelledNote show={start.cancelled} />
        <ProblemBanner error={start.error} />
      </section>
    </div>
  );
}
