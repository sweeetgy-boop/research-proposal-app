/** 제안서 검토 — 새 검토서(앱에서 만든 제안서 또는 한글 파일)와 내 검토서·자가 점검 목록.
 *  AI 를 부르는 단추는 누를 때만 부른다. 제목·읽은 글은 사용자·AI 글이라 글자로만 그린다. */
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  ArrowRight,
  ClipboardCheck,
  FileText,
  FileUp,
  Sparkles,
} from "lucide-react";
import { useRuns } from "@/api/hooks";
import { Button, buttonVariants } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { StatusChip } from "@/components/ui/status-chip";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { relativeEdited } from "@/features/home/runView";
import { useProject } from "@/features/projects/api";
import { cn } from "@/lib/utils";
import {
  type FeasDocBrief,
  type UploadOut,
  useReviews,
  useStartReview,
  useUpload,
} from "./api";
import { proposalRunId, SELF_CHECK_KIND } from "./model";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
/** 초안이 있는 제안서만 검토할 수 있다 */
const READY = new Set([
  "drafted",
  "draft_reviewing",
  "editing",
  "final_reviewing",
  "final_reviewed",
  "finalized",
]);

function FromProposal({ projectId }: { projectId: string }) {
  const runs = useRuns();
  const project = useProject(projectId);
  const start = useStartReview();
  const navigate = useNavigate();
  const id = React.useId();
  const ready = (runs.data?.runs ?? []).filter(
    (r) => READY.has(r.status) && !r.legacy,
  );
  const preset = project.data ? proposalRunId(project.data.project) : null;
  const [picked, setPicked] = React.useState("");
  const value =
    picked || (preset && ready.some((r) => r.run_id === preset) ? preset : "");
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!value || start.pending) return;
    void start
      .run({ run_id: value, ...(projectId ? { project_id: projectId } : {}) })
      .then((out) => out && navigate(`/feasibility/${out.doc.doc_id}`));
  };
  return (
    <form
      onSubmit={submit}
      className={cn(card, "space-y-3")}
      aria-labelledby={`${id}-title`}
    >
      <h2
        id={`${id}-title`}
        className="flex items-center gap-2 text-base font-semibold"
      >
        <FileText className="size-4" aria-hidden="true" />
        앱에서 만든 제안서로
      </h2>
      {runs.isLoading ? (
        <SkeletonBlock className="h-10" />
      ) : ready.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          초안까지 만든 제안서가 없습니다. 제안서를 먼저 만들거나 한글 파일을
          올려 주십시오.
        </p>
      ) : (
        <div className="space-y-1.5">
          <Label htmlFor={id}>검토할 제안서</Label>
          <Select
            id={id}
            value={value}
            onChange={(e) => setPicked(e.target.value)}
          >
            <option value="">제안서를 고르십시오</option>
            {ready.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.title?.trim() || "제목 미정"}
              </option>
            ))}
          </Select>
        </div>
      )}
      <ProblemBanner error={start.error} />
      <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="AI 검토" />
      <AiCancelledNote show={start.cancelled} />
      <Button type="submit" disabled={!value || start.pending}>
        <Sparkles aria-hidden="true" />
        {start.pending ? "AI가 검토하는 중…" : "검토서 만들기"}
      </Button>
    </form>
  );
}

function UploadPreview({ out }: { out: UploadOut }) {
  return (
    <div
      className="space-y-2 rounded-lg border bg-muted/40 p-3 text-sm"
      aria-label="읽은 항목"
    >
      <p className="font-semibold">읽은 항목 {out.found.length}개</p>
      <dl className="grid gap-x-3 gap-y-1 sm:grid-cols-[10rem_1fr]">
        {out.found.map((f) => (
          <React.Fragment key={f.key}>
            <dt className="text-muted-foreground">{f.title}</dt>
            <dd className="min-w-0 break-words">{f.text}</dd>
          </React.Fragment>
        ))}
      </dl>
      {out.not_found.length > 0 && (
        <p className="text-muted-foreground" data-testid="not-found">
          찾지 못한 항목(빈칸으로 둡니다): {out.not_found.join(", ")}
        </p>
      )}
      {(out.unclear ?? []).length > 0 && (
        <ul className="space-y-0.5 font-medium text-apricot-foreground" data-testid="unclear" aria-label="확인 필요">
          {(out.unclear ?? []).map((u) => (
            <li key={u.key}>
              확인 필요: {u.title} — {u.reason}
            </li>
          ))}
        </ul>
      )}
      {out.truncated && (
        <p className="text-muted-foreground">
          글이 길어 뒷부분은 읽지 않았습니다.
        </p>
      )}
    </div>
  );
}

function FromFile({ projectId }: { projectId: string }) {
  const upload = useUpload();
  const start = useStartReview();
  const navigate = useNavigate();
  const id = React.useId();
  const [file, setFile] = React.useState<File | null>(null);
  const out = upload.data;
  const send = (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || upload.isPending) return;
    upload.mutate({ file, ...(projectId ? { projectId } : {}) });
  };
  return (
    <form
      onSubmit={send}
      className={cn(card, "space-y-3")}
      aria-labelledby={`${id}-title`}
    >
      <h2
        id={`${id}-title`}
        className="flex items-center gap-2 text-base font-semibold"
      >
        <FileUp className="size-4" aria-hidden="true" />
        한글 파일(HWPX)로
      </h2>
      <div className="space-y-1.5">
        <Label htmlFor={id}>제안서 파일</Label>
        <input
          id={id}
          type="file"
          accept=".hwpx"
          className="block w-full text-sm file:mr-3 file:rounded-md file:border file:bg-card file:px-3 file:py-2 file:text-sm"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            upload.reset();
          }}
        />
        <p className="text-xs text-muted-foreground">
          연구과제 제안서 양식의 한글 파일. 항목 제목으로 칸을 찾고, 못 찾은
          항목은 빈칸으로 둡니다.
        </p>
      </div>
      <ProblemBanner error={upload.error ?? start.error} />
      {out && <UploadPreview out={out} />}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          variant={out ? "outline" : "default"}
          disabled={!file || upload.isPending}
        >
          {upload.isPending ? "읽는 중…" : "파일 읽기"}
        </Button>
        {out && (
          <Button
            type="button"
            disabled={start.pending}
            onClick={() =>
              void start
                .run({ upload_doc_id: out.doc.doc_id })
                .then((r) => r && navigate(`/feasibility/${r.doc.doc_id}`))
            }
          >
            <Sparkles aria-hidden="true" />
            {start.pending ? "AI가 검토하는 중…" : "AI 검토 시작"}
          </Button>
        )}
      </div>
      <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="AI 검토" />
      <AiCancelledNote show={start.cancelled} />
    </form>
  );
}

function DocLine({ doc }: { doc: FeasDocBrief }) {
  const self = doc.kind === SELF_CHECK_KIND;
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-lg border px-3 py-2.5">
      <div className="min-w-0 flex-1 basis-48">
        <p className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs font-semibold">
            {self ? (
              <ClipboardCheck className="size-3.5" aria-hidden="true" />
            ) : (
              <FileText className="size-3.5" aria-hidden="true" />
            )}
            {doc.kind_label}
          </span>
          {!doc.reviewed && <StatusChip status="writing">검토 전</StatusChip>}
        </p>
        <p className="mt-1 break-words text-sm font-medium">{doc.title}</p>
        <p className="text-xs text-muted-foreground">
          {doc.project ? `${doc.project.title} · ` : ""}
          {relativeEdited(doc.updated_at)}
        </p>
      </div>
      <Link
        to={`/feasibility/${doc.doc_id}`}
        className={buttonVariants({ variant: "outline", size: "sm" })}
        aria-label={`열기 — ${doc.title}`}
      >
        열기
        <ArrowRight aria-hidden="true" />
      </Link>
    </li>
  );
}

export default function FeasibilityList() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const reviews = useReviews();
  const docs = reviews.data?.docs ?? [];
  return (
    <div className="space-y-4">
      <header className={cn(card, "space-y-2")}>
        <Eyebrow>REVIEW</Eyebrow>
        <h1 className="text-2xl font-bold tracking-tight">제안서 검토</h1>
        <p className="text-sm text-muted-foreground">
          제안서를 연구과제 타당성 검토 서식(수행기준 별지 제2호서식)으로
          정리합니다. 중복성은 유사과제 검색 결과를 그대로 쓰고, 등급은 AI의
          참고 제안으로만 보입니다 — 한글 파일의 확정 등급 칸은 비워 둡니다.
        </p>
      </header>
      <div className="grid gap-4 lg:grid-cols-2">
        <FromProposal projectId={projectId} />
        <FromFile projectId={projectId} />
      </div>
      <section
        aria-labelledby="feas-list-title"
        className={cn(card, "space-y-3")}
      >
        <h2 id="feas-list-title" className="text-base font-semibold">
          내 검토서·자가 점검
        </h2>
        <ProblemBanner error={reviews.error} />
        {reviews.isLoading ? (
          <SkeletonBlock className="h-16" />
        ) : docs.length === 0 ? (
          <EmptyState
            title="아직 만든 검토서가 없습니다"
            description="위에서 제안서를 고르거나 한글 파일을 올리면 검토서가 생깁니다."
          />
        ) : (
          <ul className="space-y-2">
            {docs.map((d) => (
              <DocLine key={d.doc_id} doc={d} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
