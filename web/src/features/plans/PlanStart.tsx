/** 연구계획서로 이어 쓰기 — 과제 폴더 단추가 여는 화면(`/plans/new?project=…&run=…`).
 *  누르면 AI 가 한 번 돈다: 제안서 항목을 옮기고, 선행연구 표는 유사과제 검색 결과로, 비어 있는 칸만 문장 초안. */
import { useNavigate, useSearchParams } from "react-router";
import { FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { useProject } from "@/features/projects/api";
import { projectTitle } from "@/features/projects/model";
import { cn } from "@/lib/utils";
import { useFromProposal } from "./api";
import { BackLink, card } from "./parts";

export default function PlanStart() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const runId = params.get("run") ?? "";
  const project = useProject(projectId);
  const start = useFromProposal();
  const navigate = useNavigate();
  const title = project.data ? projectTitle(project.data.project) : "";
  return (
    <div className="space-y-4">
      <BackLink projectId={projectId} />
      <section className={cn(card, "space-y-3")} aria-labelledby="plan-start-title">
        <Eyebrow>RESEARCH PLAN</Eyebrow>
        <h1 id="plan-start-title" className="text-2xl font-bold tracking-tight">
          연구계획서로 이어 쓰기
        </h1>
        {title && <p className="break-words text-sm font-medium">{title}</p>}
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>제안서의 항목을 연구계획서(세칙 별지 제3호서식) 칸으로 옮깁니다.</li>
          <li>선행연구 표와 중복 여부 판정사유는 유사과제 검색 결과로 채웁니다. 서명하는 칸은 비워 둡니다.</li>
          <li>비어 있는 칸은 AI가 제안서에 적힌 내용으로만 문장 초안을 씁니다. 제안서에 없는 수치는 넣지 않습니다.</li>
          <li>연구개발비는 다음 화면의 표에 직접 넣으면 앱이 계산합니다.</li>
        </ul>
        {!runId ? (
          <p className="text-sm text-muted-foreground">이 과제에는 앱에서 만든 제안서가 없습니다.</p>
        ) : (
          <Button
            type="button"
            disabled={start.pending}
            onClick={() =>
              void start
                .run({ run_id: runId, ...(projectId ? { project_id: projectId } : {}) })
                .then((out) => out && navigate(`/plans/${out.doc.doc_id}`, { replace: true }))
            }
          >
            <FileText aria-hidden="true" />
            {start.pending ? "쓰는 중…" : "이어 쓰기 시작"}
          </Button>
        )}
        <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="연구계획서 이어 쓰기" />
        <AiCancelledNote show={start.cancelled} />
        <ProblemBanner error={start.error} />
      </section>
    </div>
  );
}
