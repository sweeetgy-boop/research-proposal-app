/** 연구보고서(최종보고서) 화면 `/final-reports/:docId` — 자료 → 목차 → 쓰기 → 확인 → 본문 → 한글 파일, 이전 판 (ADR 0140).
 *  공유받은 사람과 관리자에게는 본문과 한글 파일만 보인다. */
import * as React from "react";
import { Link, useParams } from "react-router";
import { ArrowLeft, ChevronDown } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { useLeaveGuard } from "@/lib/useLeaveGuard";
import { cn } from "@/lib/utils";
import { isActive, type OwnView, type ReportView, type ReadView, useAbout, useProgress, useReport } from "./api";
import { Checks } from "./Checks";
import { Download } from "./Download";
import { keptOutlines, outlineText } from "./keptOutlines";
import { firstChecked, hasText, namesOf, partsOf, partWith } from "./model";
import { OutlineEditor } from "./OutlineEditor";
import { Progress } from "./Progress";
import { ReportBody } from "./ReportBody";
import { type Opened, SourcePane } from "./SourcePane";
import { Sources } from "./Sources";
import { Versions } from "./Versions";

const card = "rounded-xl border bg-card shadow-card";
type StepId = "sources" | "outline" | "write" | "checks" | "body" | "file" | "versions";

/** 접는 묶음 — 접어도 지우지 않는다(고치던 목차가 남게) */
function Step({ id, title, open, onToggle, children }: { id: StepId; title: string; open: boolean; onToggle: () => void; children: React.ReactNode }) {
  return (
    <section className={card} aria-labelledby={`step-${id}`} data-testid={`step-${id}`}>
      <h2 id={`step-${id}`} className="text-lg font-bold tracking-tight">
        <button type="button" aria-expanded={open} aria-controls={`step-${id}-body`} onClick={onToggle} className="flex min-h-12 w-full items-center justify-between gap-2 px-4 text-left sm:px-5">
          {title}
          <ChevronDown className={cn("size-5 shrink-0 transition-transform", open && "rotate-180")} aria-hidden="true" />
        </button>
      </h2>
      <div id={`step-${id}-body`} tabIndex={-1} hidden={!open} className="px-4 pb-4 sm:px-5 sm:pb-5">
        {children}
      </div>
    </section>
  );
}

function Header({ view }: { view: ReportView }) {
  const about = useAbout();
  return (
    <header className={cn(card, "space-y-2 p-4 sm:p-5")}>
      <Eyebrow>FINAL REPORT</Eyebrow>
      <UntrustedText as="p" className="text-sm text-muted-foreground" text={view.kind_label} />
      <h1 className="break-words text-2xl font-bold tracking-tight">{view.title}</h1>
      {about.data && <p className="text-sm text-muted-foreground">{about.data.about}</p>}
    </header>
  );
}

/** 그려진 뒤 그 자리로 — 부분을 바꾸거나 묶음을 편 다음 프레임에 찾는다 */
function useJump() {
  const [target, setTarget] = React.useState<{ id: string } | null>(null);
  React.useEffect(() => {
    const el = target && document.getElementById(target.id);
    if (!el) return;
    el.scrollIntoView?.({ block: "center" });
    el.focus({ preventScroll: true });
  }, [target]);
  return (id: string) => setTarget({ id });
}

/** 끌어 놓기 칸 밖에 떨어뜨린 파일 — 브라우저가 그 파일을 열어 화면을 떠나지 않게 막는다 */
function useNoStrayDrop() {
  React.useEffect(() => {
    const block = (e: DragEvent) => {
      if (e.defaultPrevented || !e.dataTransfer?.types.includes("Files")) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = "none";
    };
    window.addEventListener("dragover", block);
    window.addEventListener("drop", block);
    return () => {
      window.removeEventListener("dragover", block);
      window.removeEventListener("drop", block);
    };
  }, []);
}

/** 저장하지 않은 목차나 올리던 파일을 두고 떠날 때 */
function Leaving({ docId, outline, uploads }: { docId: string; outline: boolean; uploads: number }) {
  const { toast } = useToast();
  const copy = async () => {
    const mine = keptOutlines.get(docId);
    try {
      await navigator.clipboard.writeText(mine ? outlineText(mine.edited) : "");
      toast("고친 목차를 복사했습니다.", "success");
    } catch {
      toast("복사하지 못했습니다.", "error");
    }
  };
  const { asking, leave, stay } = useLeaveGuard(outline || uploads > 0);
  return (
    <Dialog
      open={asking}
      onClose={stay}
      title="이 화면을 떠나시겠습니까?"
      footer={
        <>
          <Button variant="outline" onClick={leave}>
            그래도 나가기
          </Button>
          <Button onClick={stay}>머물기</Button>
        </>
      }
    >
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {uploads > 0 && <li>아직 올리지 못한 파일이 {uploads}개 있습니다. 지금 나가면 올리기를 멈춥니다.</li>}
        {outline && (
          <li>
            고친 목차를 저장하지 않았습니다. 이 창을 닫거나 로그아웃하면 사라집니다.{" "}
            <button type="button" className="min-h-8 underline underline-offset-2" onClick={() => void copy()}>
              목차 복사
            </button>
          </li>
        )}
      </ul>
    </Dialog>
  );
}

function Own({ view }: { view: OwnView }) {
  const progress = useProgress(view.doc_id, view.version, true);
  const job = progress.data?.job ?? null;
  const locked = isActive(job);
  const names = React.useMemo(() => namesOf(view), [view]);
  const parts = React.useMemo(() => partsOf(view, names), [view, names]);
  const [part, setPart] = React.useState("");
  const [opened, setOpened] = React.useState<Opened | null>(null);
  const from = React.useRef<HTMLElement | null>(null);
  const jump = useJump();
  const [dirty, setDirty] = React.useState(false);
  const [uploads, setUploads] = React.useState(0);
  useNoStrayDrop();
  const sources = React.useMemo(() => new Set(view.sources.map((s) => s.id)), [view.sources]);
  const written = hasText(view);
  const [touched, setTouched] = React.useState<Partial<Record<StepId, boolean>>>({});
  const usual: Record<StepId, boolean> = {
    sources: view.sources.length === 0 || !view.outline_ready,
    outline: view.sources.length > 0 && !view.outline_ready,
    write: view.outline_ready,
    checks: view.displaced.length > 0 || (written && !locked),
    body: written,
    file: written && !locked,
    versions: false,
  };
  const step = (id: StepId, title: string) => {
    const open = touched[id] ?? usual[id];
    return { id, title, open, onToggle: () => setTouched({ ...touched, [id]: !open }) };
  };
  const onSource = (next: Opened) => {
    if (!opened) from.current = document.activeElement as HTMLElement | null;
    setOpened(next);
  };
  const close = () => {
    setOpened(null);
    from.current?.focus?.();
  };
  const onPlace = (id: string) => {
    const found = partWith(view.report, id);
    if (!found) return;
    setPart(found);
    setTouched({ ...touched, body: true });
    jump(id.includes(".") || id === "practical" ? "step-body" : `b-${id}`);
  };
  const onNumber = (id: string) => {
    setTouched({ ...touched, checks: true });
    // 목록에서 빠진 숫자면 묶음의 제목으로
    jump(view.number_conflicts.some((c) => c.id === id) ? `number-${id}` : "check-numbers");
  };
  return (
    <div className={cn("grid gap-4", opened && "lg:grid-cols-[minmax(0,1fr)_22rem]")}>
      <div className={cn("min-w-0 space-y-4", opened && "max-lg:pb-[60vh]")}>
        <Step {...step("sources", "1. 자료 올리기")}>
          <Sources view={view} locked={locked} onLeft={setUploads} />
        </Step>
        <Step {...step("outline", "2. 목차 정하기")}>
          <OutlineEditor view={view} locked={locked} onDirty={setDirty} onStarted={() => setTouched({ ...touched, outline: false, write: true })} />
        </Step>
        <Step {...step("write", "3. 쓰기")}>
          <Progress view={view} names={names} job={job} error={progress.error} />
        </Step>
        <Step {...step("checks", "4. 확인할 것")}>
          <Checks view={view} names={names} locked={locked} onSource={onSource} onPlace={onPlace} />
        </Step>
        <Step {...step("body", "5. 본문 읽기")}>
          <ReportBody view={view} names={names} parts={parts} part={part} onPart={setPart} locked={locked} onSource={onSource} onNumber={onNumber} onCheck={() => onPlace(firstChecked(view.report) ?? "")} />
        </Step>
        <Step {...step("file", "6. 한글 파일")}>
          <Download view={view} />
        </Step>
        <Step {...step("versions", "이전 판")}>
          <Versions view={view} locked={locked} open={touched.versions ?? false} />
        </Step>
      </div>
      <Leaving docId={view.doc_id} outline={dirty} uploads={uploads} />
      {opened && <SourcePane docId={view.doc_id} sources={sources} opened={opened} onClose={close} />}
    </div>
  );
}

function ReadReport({ view }: { view: ReadView }) {
  const names = React.useMemo(() => namesOf(view), [view]);
  const parts = React.useMemo(() => partsOf(view, names), [view, names]);
  const [part, setPart] = React.useState("");
  return (
    <div className={cn(card, "space-y-4 p-4 sm:p-5")}>
      <p className="text-sm text-muted-foreground">{view.shared ? "공유받은 문서입니다." : "다른 사람의 문서입니다."} 읽기만 할 수 있습니다.</p>
      <Download view={view} />
      <h2 className="text-lg font-bold tracking-tight">본문</h2>
      <ReportBody view={view} names={names} parts={parts} part={part} onPart={setPart} />
    </div>
  );
}

export default function ReportScreen() {
  const { docId = "" } = useParams();
  const q = useReport(docId);
  const view = q.data;
  useCrumbTitle(view?.title ?? "");
  if (q.isPending) return <SkeletonBlock className="h-64" />;
  if (!view) return <ProblemBanner error={q.error} onRetry={() => void q.refetch()} />;
  const back = view.shared ? { to: "/shares/received", label: "공유받은 문서" } : view.editable && view.project_id ? { to: `/projects/${view.project_id}`, label: "과제 폴더" } : { to: "/projects", label: "내 과제" };
  return (
    <div className="space-y-4">
      <Link to={back.to} className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" />
        {back.label}
      </Link>
      <Header view={view} />
      {/* 다시 읽다 실패해도 보던 것을 지우지 않는다 */}
      <ProblemBanner error={q.error} onRetry={() => void q.refetch()} />
      {view.editable ? <Own key={view.doc_id} view={view} /> : <ReadReport view={view} />}
    </div>
  );
}
