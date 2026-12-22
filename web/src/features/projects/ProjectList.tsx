/** 내 과제 — 과제마다 현재 단계·다음 기한·문서 수·최근 수정. 기존 제안서는 서버가 과제 하나씩으로 묶어 준다.
 *  제목은 사용자·AI 글일 수 있어 글자로만 그린다. */
import * as React from "react";
import { Link, useNavigate } from "react-router";
import { CalendarClock, FilePlus2, FolderOpen, FolderPlus, Files, Lock } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ProgressBar } from "@/components/ui/progress-bar";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { relativeEdited } from "@/features/home/runView";
import { useCreateProject, useProjects } from "./api";
import { LockedDocRow } from "./LockedDocRow";
import { nextDeadlineText, projectTitle, stagePercent, stageTone } from "./model";

function NewProjectForm({ onDone }: { onDone: () => void }) {
  const [title, setTitle] = React.useState("");
  const create = useCreateProject();
  const navigate = useNavigate();
  const id = React.useId();
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const text = title.trim();
    if (!text || create.isPending) return;
    create.mutate(text, { onSuccess: (out) => navigate(`/projects/${out.project.id}`) });
  };
  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border bg-card p-4 shadow-card" aria-label="새 과제 만들기">
      <div className="space-y-1.5">
        <Label htmlFor={id}>과제 제목</Label>
        <Input id={id} value={title} maxLength={200} autoFocus onChange={(e) => setTitle(e.target.value)} placeholder="예: 선로 배수 개선 연구" />
        <p className="text-xs text-muted-foreground">제안서 없이 과제부터 만들 때 씁니다. 새 제안서를 쓰면 과제는 저절로 생깁니다.</p>
      </div>
      <ProblemBanner error={create.error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!title.trim() || create.isPending}>
          {create.isPending ? "만드는 중…" : "과제 만들기"}
        </Button>
        <Button type="button" variant="outline" onClick={onDone}>
          취소
        </Button>
      </div>
    </form>
  );
}

function ProjectRow({ project }: { project: ProjectRef }) {
  const title = projectTitle(project);
  const deadline = nextDeadlineText(project);
  const count = project.doc_count ?? project.documents?.length ?? 0;
  return (
    <li className="rounded-xl border bg-card p-4 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-56">
          <Link
            to={`/projects/${project.id}`}
            className="break-words text-base font-semibold underline-offset-4 hover:underline focus-visible:underline"
          >
            {title}
          </Link>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
            <span className="inline-flex items-center gap-1">
              <Files className="size-4" aria-hidden="true" />
              문서 {count}건
            </span>
            <span className="inline-flex items-center gap-1">
              <CalendarClock className="size-4" aria-hidden="true" />
              {deadline ? <span>다음 기한: {deadline}</span> : <span>다음 기한 없음</span>}
            </span>
            {project.updated_at && <span>{relativeEdited(project.updated_at)}</span>}
          </p>
        </div>
        <div className="flex w-full shrink-0 flex-col gap-1.5 sm:w-40">
          {project.stage_label && (
            <StatusChip status={stageTone(project.stage)} className="self-start">
              현재 단계: {project.stage_label}
            </StatusChip>
          )}
          <ProgressBar value={stagePercent(project.stage_steps)} label={`${title} 과제 단계`} showValue={false} />
        </div>
      </div>
    </li>
  );
}

export default function ProjectList() {
  const q = useProjects();
  const [adding, setAdding] = React.useState(false);
  const projects = q.data?.projects ?? [];
  const lockedDocs = q.data?.locked_docs ?? []; // 과제에 달리지 않은 잠긴 문서(ADR 0108) — 사라지지 않게 여기 보인다
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight">내 과제</h1>
          {q.data && (
            <span className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-semibold tabular-nums text-primary-soft-foreground">
              <span className="sr-only">전체 </span>
              {projects.length}
              <span className="sr-only">건</span>
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" onClick={() => setAdding((v) => !v)} aria-expanded={adding}>
            <FolderPlus aria-hidden="true" />새 과제
          </Button>
          <Link to="/new" className={buttonVariants()}>
            <FilePlus2 aria-hidden="true" />새 제안서
          </Link>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">
        한 과제 아래에 제안서와 검토서·계획서·보고서를 묶어 둡니다. 제안서를 쓰면 과제가 하나 생깁니다.
      </p>
      {adding && <NewProjectForm onDone={() => setAdding(false)} />}
      {q.isPending && <SkeletonBlock lines={5} />}
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {q.data && projects.length === 0 && (
        <EmptyState icon={FolderOpen} title="아직 과제가 없습니다" description="새 제안서에서 아이디어를 입력하면 과제가 하나 생기고 여기에 쌓입니다." />
      )}
      {projects.length > 0 && (
        <ul className="space-y-3" aria-label="과제 목록">
          {projects.map((p) => (
            <ProjectRow key={p.id} project={p} />
          ))}
        </ul>
      )}
      {lockedDocs.length > 0 && (
        <section aria-labelledby="locked-docs-title" className="space-y-2 rounded-xl border bg-card p-4 shadow-card">
          <h2 id="locked-docs-title" className="flex items-center gap-2 text-base font-bold tracking-tight">
            <Lock className="size-4" aria-hidden="true" />
            잠긴 문서 <span className="text-sm font-semibold text-muted-foreground tabular-nums">{lockedDocs.length}건</span>
          </h2>
          <ul className="space-y-2" aria-label="잠긴 문서 목록">
            {lockedDocs.map((d) => (
              <LockedDocRow key={d.doc_id} doc={d} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
