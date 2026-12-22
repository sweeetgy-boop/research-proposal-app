/** 과제 폴더 — 한 과제의 단계·착수일·완료예정일·기한·문서, 기능이 등록한 동작 버튼과 패널.
 *  문서 종류의 이름과 여는 주소는 그 문서를 만드는 기능이 등록한 것을 쓴다(`useDocKinds`) — 모르는 종류는
 *  서버가 준 이름("문서")으로 줄만 보인다. 제목·문서 이름은 사용자·AI 글일 수 있어 글자로만 그린다.
 *  잠긴 문서(ADR 0108 — 더 새 버전에서 만든 문서)는 [열기] 대신 "잠김" 표시와 안내, [지우기]만 보인다. */
import * as React from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowLeft, ArrowRight, CalendarClock, FileText, Pencil, Trash2 } from "lucide-react";
import type { DeadlineRef, DocRef, ProjectRef } from "@/app/feature";
import { useCrumbTitle } from "@/app/crumbTitle";
import { ErrorBoundary } from "@/app/ErrorBoundary";
import { useDocKinds, useProjectActions, useProjectPanels } from "@/app/useFeatures";
import { isApiError } from "@/api/client";
import { Button, buttonVariants } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { relativeEdited } from "@/features/home/runView";
import { cn } from "@/lib/utils";
import { useDeleteProject, usePatchProject, useProject, type ProjectPatch } from "./api";
import { LockedDocRow } from "./LockedDocRow";
import { DATE_MAX, DATE_MIN, DATE_RANGE_NOTE, dateInRange, daysLeftText, docStatusView, formatDay, isLocked, projectTitle, stageTone, UNKNOWN_KIND, type FolderDoc } from "./model";
import { StageSteps } from "./StageSteps";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

function TitleBlock({ project, onSave, saving }: { project: ProjectRef; onSave: (title: string) => void; saving: boolean }) {
  const [editing, setEditing] = React.useState(false);
  const [text, setText] = React.useState("");
  const title = projectTitle(project);
  const id = React.useId();
  if (!editing) {
    return (
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h1 className="min-w-0 flex-1 break-words text-2xl font-bold tracking-tight">{title}</h1>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => {
            setText(project.title ?? "");
            setEditing(true);
          }}
        >
          <Pencil aria-hidden="true" />
          제목 고치기
        </Button>
      </div>
    );
  }
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const next = text.trim();
    if (!next) return;
    if (next !== (project.title ?? "")) onSave(next);
    setEditing(false);
  };
  return (
    <form onSubmit={submit} className="space-y-2" aria-label="과제 제목 고치기">
      <Label htmlFor={id}>과제 제목</Label>
      <Input id={id} value={text} maxLength={200} autoFocus onChange={(e) => setText(e.target.value)} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={!text.trim() || saving}>
          저장
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={() => setEditing(false)}>
          취소
        </Button>
      </div>
    </form>
  );
}

/** 날짜 칸 — 치는 동안의 값은 칸 안에만 두고, **칸을 벗어나거나 Enter 를 누를 때** 서버 값과 다르면 한 번 저장한다.
 *  (치는 도중의 값은 `0002-12-31` 처럼 온전하지 않다 — 글자마다 저장하면 틀린 날짜가 들어가고 마지막 글자가 버려진다.)
 *  저장하는 동안에도 칸을 막지 않는다. 덜 적은 날짜·범위(2000~2100) 밖의 날짜는 보내지 않고 안내한다.
 *  서버 값이 바뀌면(저장이 끝났거나 다른 곳에서 바뀜) 칸의 값을 그 값으로 맞춘다 — 칸을 새로 만들지 않아 포커스는 남는다. */
function DateField({ label, value, onCommit }: { label: string; value: string | null | undefined; onCommit: (next: string | null) => void }) {
  const id = React.useId();
  const saved = value ?? "";
  const [text, setText] = React.useState(saved);
  const [seen, setSeen] = React.useState(saved);
  const [note, setNote] = React.useState<string | null>(null);
  if (saved !== seen) {
    // 서버 값이 바뀌었다 — 그리는 중에 맞춘다(effect 로 한 박자 늦게 맞추지 않는다)
    setSeen(saved);
    setText(saved);
  }
  const commit = (input: HTMLInputElement) => {
    if (input.validity.badInput) {
      setNote("날짜를 끝까지 적어 주십시오."); // 연·월·일 가운데 일부만 적은 채 벗어났다 — 지우기로 보지 않는다
      return;
    }
    const next = input.value;
    if (next === saved) {
      setNote(null);
      return;
    }
    if (next !== "" && !dateInRange(next)) {
      setNote(DATE_RANGE_NOTE);
      return;
    }
    setNote(null);
    onCommit(next === "" ? null : next);
  };
  return (
    <div className="min-w-0 flex-1 basis-40 space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="date"
        min={DATE_MIN}
        max={DATE_MAX}
        value={text}
        aria-invalid={note ? true : undefined}
        aria-describedby={note ? `${id}-note` : undefined}
        onChange={(e) => setText(e.target.value)}
        onBlur={(e) => commit(e.currentTarget)}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit(e.currentTarget);
        }}
      />
      {note && (
        <p id={`${id}-note`} role="status" className="text-xs text-destructive">
          {note}
        </p>
      )}
    </div>
  );
}

/** 패널 하나가 실패했을 때 그 자리에 보이는 안내 — 다른 패널과 과제 폴더는 그대로 쓴다 */
function PanelFailed() {
  return <p className="text-sm text-muted-foreground">이 부분을 불러오지 못했습니다. 화면을 새로 고쳐도 같으면 관리자에게 알려 주십시오.</p>;
}

function Deadlines({ deadlines, next }: { deadlines: DeadlineRef[]; next: DeadlineRef | null | undefined }) {
  if (deadlines.length === 0) {
    return <p className="text-sm text-muted-foreground">완료예정일을 넣으면 여기에 기한이 보입니다.</p>;
  }
  return (
    <ul className="space-y-2" aria-label="기한 목록">
      {deadlines.map((d) => {
        const isNext = next?.key === d.key;
        const left = daysLeftText(d);
        const past = typeof d.days_left === "number" && d.days_left < 0;
        return (
          <li
            key={d.key}
            data-next={isNext || undefined}
            className={cn(
              "flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg border px-3 py-2 text-sm",
              isNext && "border-primary bg-primary-soft",
              past && "text-muted-foreground",
            )}
          >
            <span className="min-w-0 flex-1 basis-40">
              <span className="font-semibold">{d.label}</span>
              {isNext && <span className="ml-2 rounded-md bg-primary px-1.5 py-0.5 text-xs font-semibold text-primary-foreground">다음 기한</span>}
              {d.basis && <span className="mt-0.5 block text-xs text-muted-foreground">근거: {d.basis}</span>}
            </span>
            <span className="shrink-0 tabular-nums">
              {formatDay(d.date)}
              {left && <span className="ml-2 font-semibold">{left}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function DocRow({ doc }: { doc: DocRef }) {
  const kinds = useDocKinds();
  const kind = kinds.of(doc.kind)?.label ?? doc.kind_label ?? UNKNOWN_KIND;
  const to = kinds.open(doc);
  const status = docStatusView(doc);
  const title = doc.title?.trim() || "제목 미정";
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-lg border px-3 py-2.5">
      <div className="min-w-0 flex-1 basis-48">
        <p className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs font-semibold">
            <FileText className="size-3.5" aria-hidden="true" />
            {kind}
          </span>
          {status && <StatusChip status={status.tone}>{status.label}</StatusChip>}
        </p>
        <p className="mt-1 break-words text-sm font-medium">{title}</p>
        {doc.updated_at && <p className="text-xs text-muted-foreground">{relativeEdited(doc.updated_at)}</p>}
      </div>
      {to && (
        <Link to={to} className={buttonVariants({ variant: "outline", size: "sm" })} aria-label={`${kind} 열기 — ${title}`}>
          열기
          <ArrowRight aria-hidden="true" />
        </Link>
      )}
    </li>
  );
}

function Folder({ project }: { project: ProjectRef }) {
  const patch = usePatchProject(project.id);
  const remove = useDeleteProject(project.id);
  const navigate = useNavigate();
  const actions = useProjectActions(project);
  const panels = useProjectPanels(project);
  const [confirming, setConfirming] = React.useState(false);
  const documents: FolderDoc[] = project.documents ?? [];
  const deadlines = project.deadlines ?? [];
  const title = projectTitle(project);
  useCrumbTitle(title);
  const save = (change: ProjectPatch) => patch.mutate(change);

  return (
    <div className="space-y-4">
      <Link to="/projects" className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" />내 과제
      </Link>
      <header className={cn(card, "space-y-4")}>
        <div>
          <Eyebrow>PROJECT</Eyebrow>
          <TitleBlock project={project} saving={patch.isPending} onSave={(t) => save({ title: t })} />
        </div>
        <section aria-labelledby="project-stage-title" className="space-y-2">
          <h2 id="project-stage-title" className="flex flex-wrap items-center gap-2 text-sm font-semibold">
            현재 단계
            {project.stage_label && <StatusChip status={stageTone(project.stage)}>{project.stage_label}</StatusChip>}
          </h2>
          <StageSteps steps={project.stage_steps ?? []} label={`${title} 과제 단계`} />
        </section>
        <div className="flex flex-wrap gap-3">
          <DateField label="착수일" value={project.started_on} onCommit={(v) => save({ started_on: v })} />
          <DateField label="완료예정일" value={project.due_on} onCommit={(v) => save({ due_on: v })} />
        </div>
        <ProblemBanner error={patch.error} />
      </header>

      <section aria-labelledby="project-deadlines-title" className={cn(card, "space-y-3")}>
        <h2 id="project-deadlines-title" className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <CalendarClock className="size-5" aria-hidden="true" />
          기한
        </h2>
        <Deadlines deadlines={deadlines} next={project.next_deadline} />
      </section>

      <section aria-labelledby="project-docs-title" className={cn(card, "space-y-3")}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="project-docs-title" className="text-lg font-bold tracking-tight">
            문서 <span className="text-sm font-semibold text-muted-foreground tabular-nums">{documents.length}건</span>
          </h2>
        </div>
        {documents.length === 0 ? (
          <EmptyState
            icon={FileText}
            title="아직 문서가 없습니다"
            description={`새 제안서를 쓰면 이 과제가 아니라 새 과제에 들어갑니다.${actions.length > 0 ? " 이 과제에서 할 수 있는 일은 아래 단추로 엽니다." : ""}`}
          />
        ) : (
          <ul className="space-y-2" aria-label="문서 목록">
            {documents.map((d) => (isLocked(d) ? <LockedDocRow key={d.doc_id} doc={d} /> : <DocRow key={d.doc_id} doc={d} />))}
          </ul>
        )}
        {actions.length > 0 && (
          <div className="flex flex-wrap gap-2 border-t pt-3" role="group" aria-label="이 과제에서 할 수 있는 일">
            {actions.map((a) => (
              <Link key={a.id} to={a.to(project)} className={buttonVariants({ variant: "outline" })}>
                {a.label}
              </Link>
            ))}
          </div>
        )}
      </section>

      {panels.map((p) => (
        <section key={p.id} data-panel={p.id} className={card}>
          {/* 패널 하나의 오류(코드를 받지 못함·그리다 실패)가 과제 폴더 전체를 죽이지 않게 그 자리에 가둔다 */}
          <ErrorBoundary resetKey={project.id} fallback={<PanelFailed />}>
            <React.Suspense fallback={<SkeletonBlock lines={3} />}>
              <p.Component project={project} />
            </React.Suspense>
          </ErrorBoundary>
        </section>
      ))}

      {documents.length === 0 && (
        <section aria-label="과제 지우기" className="space-y-2">
          {!confirming ? (
            <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(true)}>
              <Trash2 aria-hidden="true" />
              과제 지우기
            </Button>
          ) : (
            <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="과제 지우기 확인">
              <span>문서가 없는 이 과제를 지웁니다. 되돌릴 수 없습니다.</span>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                disabled={remove.isPending}
                onClick={() => remove.mutate(undefined, { onSuccess: () => navigate("/projects") })}
              >
                지우기
              </Button>
              <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(false)}>
                취소
              </Button>
            </div>
          )}
          <ProblemBanner error={remove.error} />
        </section>
      )}
    </div>
  );
}

export default function ProjectFolder() {
  const { id = "" } = useParams();
  const q = useProject(id);
  if (q.isPending) return <SkeletonBlock lines={6} />;
  if (q.error) {
    const missing = isApiError(q.error) && q.error.status === 404;
    return (
      <div className="space-y-3">
        {missing ? (
          <EmptyState
            title="과제를 찾을 수 없습니다"
            description="지워졌거나 다른 계정의 과제입니다."
            action={
              <Link to="/projects" className={buttonVariants({ variant: "outline" })}>
                내 과제로
              </Link>
            }
          />
        ) : (
          <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
        )}
      </div>
    );
  }
  return <Folder project={q.data.project} />;
}
