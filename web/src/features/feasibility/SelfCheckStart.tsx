/** 제출 전 자가 점검 시작 — 과제 폴더의 [제출 전 자가 점검] 이 여는 화면(`?project=…&run=…`).
 *  누르면 AI 가 한 번 돈다(필수 기재사항 점검 + 4개 기준 참고 판단 + 중복성 표 + 보완 권고). 등급은 매기지 않는다. */
import { Link, useNavigate, useSearchParams } from "react-router";
import { ArrowLeft, ClipboardCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { useProject } from "@/features/projects/api";
import { projectTitle } from "@/features/projects/model";
import { cn } from "@/lib/utils";
import { useStartSelfCheck } from "./api";
import { REQUIRED_BASIS, CRITERIA_BASIS } from "./model";
import { card } from "./ReviewParts";

export default function SelfCheckStart() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const runId = params.get("run") ?? "";
  const project = useProject(projectId);
  const start = useStartSelfCheck();
  const navigate = useNavigate();
  const title = project.data ? projectTitle(project.data.project) : "";
  return (
    <div className="space-y-4">
      {projectId && (
        <Link
          to={`/projects/${projectId}`}
          className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          과제 폴더
        </Link>
      )}
      <section
        className={cn(card, "space-y-3")}
        aria-labelledby="self-check-title"
      >
        <Eyebrow>SELF CHECK</Eyebrow>
        <h1 id="self-check-title" className="text-2xl font-bold tracking-tight">
          제출 전 자가 점검
        </h1>
        {title && <p className="break-words text-sm font-medium">{title}</p>}
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>필수 기재사항({REQUIRED_BASIS}) 가운데 빠진 것을 표시합니다.</li>
          <li>
            제안서 평가 기준 4개({CRITERIA_BASIS})를 AI가 참고로 판단합니다.
          </li>
          <li>
            유사과제 검색 결과를 표로 보이고 보완할 점을 권합니다. 등급은 매기지
            않습니다.
          </li>
        </ul>
        {!runId ? (
          <p className="text-sm text-muted-foreground">
            이 과제에는 앱에서 만든 제안서가 없습니다.
          </p>
        ) : (
          <Button
            type="button"
            disabled={start.pending}
            onClick={() =>
              void start
                .run(runId)
                .then(
                  (out) =>
                    out &&
                    navigate(`/feasibility/${out.doc.doc_id}`, { replace: true }),
                )
            }
          >
            <ClipboardCheck aria-hidden="true" />
            {start.pending ? "점검하는 중…" : "점검 시작"}
          </Button>
        )}
        <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="자가 점검" />
        <AiCancelledNote show={start.cancelled} />
        <ProblemBanner error={start.error} />
      </section>
    </div>
  );
}
