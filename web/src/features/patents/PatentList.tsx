/** 특허 문서 — 내 특허 문서 목록 + 과제 고르기(제안서·연구계획서) → [선행기술 조사 시작].
 *  `?project=<과제 id>` 로 오면 그 과제를 골라 둔다. 고르기는 요청을 보내지 않는다 — 단추를 눌렀을 때만 서버가
 *  검색·AI 를 부른다. */
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { FileSearch, ScrollText } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { relativeEdited } from "@/features/home/runView";
import { useProject, useProjects } from "@/features/projects/api";
import { projectTitle } from "@/features/projects/model";
import { useAiCall } from "@/lib/useAiCall";
import { makePriorArt, usePatents, usePatentStored, type PatentRow, type PriorArtIn } from "./api";
import { sourcesOf } from "./model";
import { card, ReviewBanner } from "./parts";

function StartPanel({ initialProject }: { initialProject: string }) {
  const projects = useProjects();
  const [projectId, setProjectId] = React.useState(initialProject);
  const project = useProject(projectId);
  const sources = sourcesOf(project.data?.project);
  const [sourceKey, setSourceKey] = React.useState("");
  const chosen = sources.find((s) => `${s.origin}:${s.id}` === sourceKey) ?? sources[0];
  const call = useAiCall((body: PriorArtIn, signal) => makePriorArt(body, signal));
  const stored = usePatentStored();
  const navigate = useNavigate();
  const projectSelect = React.useId();
  const sourceSelect = React.useId();
  const list = projects.data?.projects ?? [];

  const start = async () => {
    if (!chosen || call.pending) return;
    const body: PriorArtIn = chosen.origin === "run" ? { run_id: chosen.id } : { plan_doc_id: chosen.id };
    const out = await call.run({ ...body, project_id: projectId || null });
    if (out) {
      stored(out.patent, out.patent);
      navigate(`/patents/${out.patent.doc_id}`);
    }
  };

  return (
    <section className={`${card} space-y-4`} aria-labelledby="patents-start">
      <h2 id="patents-start" className="text-lg font-semibold">
        과제 고르기
      </h2>
      <div className="space-y-1.5">
        <Label htmlFor={projectSelect}>과제</Label>
        <Select
          id={projectSelect}
          value={projectId}
          onChange={(e) => {
            setProjectId(e.target.value);
            setSourceKey("");
          }}
          disabled={call.pending}
        >
          <option value="">과제를 고르십시오</option>
          {list.map((p) => (
            <option key={p.id} value={p.id}>
              {projectTitle(p)}
            </option>
          ))}
          {initialProject && !list.some((p) => p.id === initialProject) && project.data && (
            <option value={initialProject}>{projectTitle(project.data.project)}</option>
          )}
        </Select>
      </div>
      {projectId && project.data && sources.length === 0 && (
        <p className="text-sm text-muted-foreground">이 과제에는 앱에서 만든 제안서·연구계획서가 없습니다.</p>
      )}
      {sources.length > 0 && (
        <div className="space-y-1.5">
          <Label htmlFor={sourceSelect}>조사할 문서</Label>
          <Select
            id={sourceSelect}
            value={chosen ? `${chosen.origin}:${chosen.id}` : ""}
            onChange={(e) => setSourceKey(e.target.value)}
            disabled={call.pending}
          >
            {sources.map((s) => (
              <option key={`${s.origin}:${s.id}`} value={`${s.origin}:${s.id}`}>
                {s.label}
              </option>
            ))}
          </Select>
          <p className="text-xs text-muted-foreground">
            그 문서의 제목·목적·방법으로 누르는 시점에 특허를 찾습니다(KIPRIS 국내 특허와 저장된 자료). 미리 모아 두지 않습니다.
          </p>
        </div>
      )}
      <ProblemBanner error={call.error} />
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="특허 찾기와 AI 대비 분석" />
      <AiCancelledNote show={call.cancelled} />
      {!call.pending && (
        <Button type="button" onClick={() => void start()} disabled={!chosen}>
          <FileSearch aria-hidden="true" />
          선행기술 조사 시작
        </Button>
      )}
    </section>
  );
}

function Row({ row }: { row: PatentRow }) {
  return (
    <li className={card}>
      <p className="text-xs font-semibold text-muted-foreground">
        {row.step}. {row.kind_label}
      </p>
      <Link to={`/patents/${row.doc_id}`} className="break-words text-base font-semibold underline-offset-4 hover:underline focus-visible:underline">
        {row.project_title || row.title || "제목 없는 문서"}
      </Link>
      {row.updated_at && <p className="mt-1 text-sm text-muted-foreground">{relativeEdited(row.updated_at)}</p>}
    </li>
  );
}

export default function PatentList() {
  const [params] = useSearchParams();
  const q = usePatents();
  const rows = q.data?.docs ?? [];
  return (
    <div className="space-y-4">
      <ReviewBanner />
      <div>
        <h1 className="text-2xl font-bold tracking-tight">특허 문서</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          선행기술 조사서 → 직무발명 신고서 초안 → 특허 명세서·청구항 초안 순서로 이어 만듭니다. 모두 변리사가 검토할 초안이며, 출원 서류로 바로
          쓰는 기능은 없습니다.
        </p>
      </div>
      <StartPanel initialProject={params.get("project") ?? ""} />
      <h2 className="pt-2 text-lg font-semibold">내 특허 문서</h2>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {q.data && rows.length === 0 && (
        <EmptyState icon={ScrollText} title="아직 만든 특허 문서가 없습니다" description="위에서 과제를 고르고 [선행기술 조사 시작]을 누르십시오." />
      )}
      {rows.length > 0 && (
        <ul className="space-y-3" aria-label="내 특허 문서 목록">
          {rows.map((r) => (
            <Row key={r.doc_id} row={r} />
          ))}
        </ul>
      )}
    </div>
  );
}
