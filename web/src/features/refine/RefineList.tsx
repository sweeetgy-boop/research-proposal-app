/** 문서 다듬기 — 내 제안서 한글 파일 올리기와 내 다듬는 문서 목록 (`/refine`).
 *  올리기는 AI 를 부르지 않는다(규칙 점검만). 제목·읽은 글은 사용자 글이라 글자로만 그린다. */
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { ArrowRight, FileUp, Wand2 } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { relativeEdited } from "@/features/home/runView";
import { cn } from "@/lib/utils";
import {
  type RefineBrief,
  type RefineCounts,
  useRefinedList,
  useUploadRefine,
} from "./api";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

export function CountLine({ counts }: { counts: RefineCounts }) {
  const parts = [
    `빠진 항목 ${counts.missing ?? 0}`,
    `근거 부족 ${counts.grounds ?? 0}`,
    `형식 문제 ${counts.format ?? 0}`,
  ];
  if (counts.drafted) parts.push(`보완 초안 ${counts.drafted}`);
  if (counts.accepted) parts.push(`받아들임 ${counts.accepted}`);
  if (counts.edited) parts.push(`직접 고침 ${counts.edited}`);
  return <span>{parts.join(" · ")}</span>;
}

function Upload({ projectId }: { projectId: string }) {
  const upload = useUploadRefine();
  const navigate = useNavigate();
  const id = React.useId();
  const [file, setFile] = React.useState<File | null>(null);
  const send = (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || upload.isPending) return;
    upload.mutate(
      { file, ...(projectId ? { projectId } : {}) },
      { onSuccess: (out) => navigate(`/refine/${out.doc.doc_id}`) },
    );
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
        <FileUp className="size-4" aria-hidden="true" />내 제안서 한글
        파일(HWPX) 올리기
      </h2>
      <div className="space-y-1.5">
        <Label htmlFor={id}>제안서 파일</Label>
        <input
          id={id}
          type="file"
          accept=".hwpx"
          className="block w-full min-w-0 text-sm file:mr-3 file:rounded-md file:border file:bg-card file:px-3 file:py-2 file:text-sm"
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            upload.reset();
          }}
        />
        <p className="text-xs text-muted-foreground">
          연구과제 제안서 양식의 한글 파일. 항목 제목으로 칸을 찾아 옮기고, 빠진
          항목·근거 부족·형식 문제를 표시합니다. 올린 원본 파일은 그대로
          보관합니다.
        </p>
      </div>
      <ProblemBanner error={upload.error} />
      <Button type="submit" disabled={!file || upload.isPending}>
        {upload.isPending ? "읽는 중…" : "파일 올리고 점검하기"}
      </Button>
    </form>
  );
}

function DocLine({ doc }: { doc: RefineBrief }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-lg border px-3 py-2.5">
      <div className="min-w-0 flex-1 basis-48">
        <p className="break-words text-sm font-medium">{doc.title}</p>
        <p className="text-xs text-muted-foreground">
          <CountLine counts={doc.counts} />
        </p>
        <p className="text-xs text-muted-foreground">
          {doc.project ? `${doc.project.title} · ` : ""}
          {relativeEdited(doc.updated_at)}
        </p>
      </div>
      <Link
        to={`/refine/${doc.doc_id}`}
        className={buttonVariants({ variant: "outline", size: "sm" })}
        aria-label={`열기 — ${doc.title}`}
      >
        열기
        <ArrowRight aria-hidden="true" />
      </Link>
    </li>
  );
}

export default function RefineList() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const list = useRefinedList();
  const docs = list.data?.docs ?? [];
  return (
    <div className="space-y-4">
      <header className={cn(card, "space-y-2")}>
        <Eyebrow>REFINE</Eyebrow>
        <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
          <Wand2 className="size-6" aria-hidden="true" />
          문서 다듬기
        </h1>
        <p className="text-sm text-muted-foreground">
          직접 쓴 제안서를 연구과제 제안서 서식(세칙 별지 제2호서식) 항목으로
          옮겨 점검하고, 문제가 있는 항목에 AI 보완 초안을 받습니다. 항목마다
          원문과 초안을 견주어 받아들인 것만 최종 글에 넣습니다. 원문에 없는
          수치·실적은 넣지 않습니다.
        </p>
      </header>
      <Upload projectId={projectId} />
      <section
        aria-labelledby="refine-list-title"
        className={cn(card, "space-y-3")}
      >
        <h2 id="refine-list-title" className="text-base font-semibold">
          내 다듬는 문서
        </h2>
        <ProblemBanner error={list.error} />
        {list.isLoading ? (
          <SkeletonBlock className="h-16" />
        ) : docs.length === 0 ? (
          <EmptyState
            title="아직 다듬는 문서가 없습니다"
            description="위에서 제안서 한글 파일을 올리면 항목별 점검 결과가 생깁니다."
          />
        ) : (
          <ul className="space-y-2" aria-label="내 다듬는 문서">
            {docs.map((d) => (
              <DocLine key={d.doc_id} doc={d} />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
