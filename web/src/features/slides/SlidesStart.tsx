/** 보고회 발표자료 만들기 — 과제 폴더 단추가 여는 화면(`/slides/new?project=…`).
 *  보고회 종류를 고르고 [초안 만들기]를 누르면 AI 가 한 번 돈다: 과제 폴더의 문서 글만 요약하고, 문서에 없는 결과·수치는 넣지 않는다. */
import * as React from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Presentation } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { useProject } from "@/features/projects/api";
import { projectTitle } from "@/features/projects/model";
import { cn } from "@/lib/utils";
import { useDraftSlides } from "./api";
import { MEETINGS, type MeetingKind } from "./model";
import { BackLink, card } from "./parts";

export default function SlidesStart() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const project = useProject(projectId);
  const start = useDraftSlides();
  const navigate = useNavigate();
  const [kind, setKind] = React.useState<MeetingKind>("kickoff");
  const title = project.data ? projectTitle(project.data.project) : "";
  return (
    <div className="space-y-4">
      <BackLink projectId={projectId} />
      <section className={cn(card, "space-y-4")} aria-labelledby="slides-start-title">
        <Eyebrow>SLIDES</Eyebrow>
        <h1 id="slides-start-title" className="text-2xl font-bold tracking-tight">
          보고회 발표자료 만들기
        </h1>
        {title && <p className="break-words text-sm font-medium">{title}</p>}
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>과제 폴더의 문서(제안서·연구계획서·연구완료(중간) 보고서)에 적힌 내용만 슬라이드로 옮깁니다.</li>
          <li>AI가 요약한 글머리도 문서에 없는 결과·수치는 넣지 않습니다. 결과가 없는 슬라이드는 "직접 채워 주십시오"로 둡니다.</li>
          <li>표(일정·연구개발비)는 문서의 값을 그대로 옮깁니다. 발표자 이름·부서 칸은 비워 둡니다.</li>
        </ul>
        <fieldset className="space-y-2">
          <legend className="text-sm font-semibold">보고회 종류</legend>
          {MEETINGS.map((m) => (
            <label
              key={m.kind}
              className={cn(
                "flex cursor-pointer items-start gap-3 rounded-lg border p-3",
                kind === m.kind ? "border-primary bg-primary-soft/40" : "border-border",
              )}
            >
              <input
                type="radio"
                name="meeting"
                value={m.kind}
                checked={kind === m.kind}
                onChange={() => setKind(m.kind)}
                className="mt-1 size-4"
              />
              <span className="min-w-0 space-y-1">
                <span className="block font-medium">{m.label}</span>
                <span className="block text-xs text-muted-foreground">{m.order}</span>
                <span className="block break-words text-xs text-muted-foreground">{m.items.join(" → ")}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {projectId ? (
          <Button
            type="button"
            disabled={start.pending}
            onClick={() =>
              void start
                .run({ project_id: projectId, kind })
                .then((out) => out && navigate(`/slides/${out.slides.doc_id}`, { replace: true }))
            }
          >
            <Presentation aria-hidden="true" />
            {start.pending ? "만드는 중…" : "초안 만들기"}
          </Button>
        ) : (
          <p className="text-sm text-muted-foreground">과제 폴더에서 [보고회 발표자료 만들기]를 눌러 주십시오.</p>
        )}
        <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="발표자료 초안" />
        <AiCancelledNote show={start.cancelled} />
        <ProblemBanner error={start.error} />
      </section>
    </div>
  );
}
