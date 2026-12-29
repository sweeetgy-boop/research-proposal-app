/** 공유 문서 화면 (ADR 0103) — `/shares/docs/:docId`. 지금 버전의 본문을 항목마다 **읽기 전용**으로 보이고, 항목마다 의견 칸을 둔다.
 *  받은 사람: 본문 고치기 단추가 없다('의견 쓰기'면 의견만). 문서 주인: 공유 관리·[해결 표시], 본문은 원래 문서 화면에서 고친다.
 *  관리자: 읽기만. 본문·의견 글은 비신뢰 텍스트 — 글자로만 그린다. */
import * as React from "react";
import { Link, useParams } from "react-router";
import { ArrowLeft, Download, Eye, PencilLine } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { useDocKinds } from "@/app/useFeatures";
import { Button, buttonVariants } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { downloadBlob } from "@/features/plans/download";
import { cn } from "@/lib/utils";
import { downloadSharedHwpx, type SharedDocView, useComments, useSharedDoc } from "./api";
import { CommentThread } from "./CommentThread";
import { ADMIN_NOTE, commentsByItem, isProposalItem, openCount, OWNER_NOTE, PROPOSAL_OWNER_NOTE, READ_ONLY_NOTE, RECEIVED_PATH, splitItems, WHOLE_KEY } from "./model";
import { ProposalBody } from "./ProposalBody";
import { ShareManager } from "./ShareManager";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

function DownloadButton({ docId }: { docId: string }) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await downloadSharedHwpx(docId);
      downloadBlob(out.blob, out.filename);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2">
      <Button variant="outline" size="sm" onClick={run} disabled={busy}>
        <Download aria-hidden="true" />
        한글 파일 내려받기
      </Button>
      <ProblemBanner error={error} />
    </div>
  );
}

function Header({ view }: { view: SharedDocView }) {
  const kinds = useDocKinds();
  const proposal = view.doc.kind === "proposal";
  const editAt = view.can.edit_body ? kinds.open({ doc_id: view.doc.id, kind: view.doc.kind, source: proposal ? "run" : "doc" }) : null;
  const recipient = view.role === "viewer" || view.role === "commenter";
  return (
    <header className={`${card} space-y-3`}>
      <div className="space-y-1">
        <Eyebrow>{recipient ? "SHARED DOCUMENT" : view.role === "owner" ? "SHARING & COMMENTS" : "SHARED DOCUMENT · READ ONLY"}</Eyebrow>
        <h1 className="whitespace-pre-wrap break-words text-2xl font-bold tracking-tight">{view.doc.title || view.doc.kind_label}</h1>
        <p className="text-sm text-muted-foreground">
          {view.doc.kind_label}
          {view.role_label ? ` · ${view.role_label}` : ""}
        </p>
      </div>
      {view.role === "owner" && (
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm" data-testid="owner-note">
          {proposal ? PROPOSAL_OWNER_NOTE : OWNER_NOTE}
        </p>
      )}
      {view.role === "admin" && (
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm" data-testid="admin-note">
          {ADMIN_NOTE}
        </p>
      )}
      {recipient && (
        <p className="flex items-start gap-2 rounded-lg border border-dashed px-3 py-2 text-sm" data-testid="read-only-note">
          <Eye className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {READ_ONLY_NOTE}
          {view.can.comment ? " 항목마다 의견을 남길 수 있습니다." : ""}
        </p>
      )}
      {(view.notices ?? []).length > 0 && (
        <ul className="space-y-1 rounded-lg border border-warning/40 bg-apricot/40 px-3 py-2 text-sm" data-testid="share-notices">
          {(view.notices ?? []).map((n, i) => (
            <UntrustedText key={i} as="li" className={cn("break-words", i === 0 && "font-semibold")} text={n} />
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {view.doc.has_hwpx && <DownloadButton docId={view.doc.id} />}
        {editAt && (
          <Link to={editAt} className={cn(buttonVariants({ variant: "outline", size: "sm" }))}>
            <PencilLine aria-hidden="true" />
            {proposal ? "제안서 화면에서 고치기" : "문서 화면에서 고치기"}
          </Link>
        )}
      </div>
    </header>
  );
}

export default function SharedDoc() {
  const { docId = "" } = useParams();
  const q = useSharedDoc(docId);
  const view = q.data;
  const comments = useComments(docId, !!view);
  useCrumbTitle(view?.doc.title ?? "");
  if (q.isPending) return <SkeletonBlock className="h-64" />;
  if (!view) return <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />;
  const rows = comments.data?.comments ?? [];
  const grouped = commentsByItem(view.items, rows);
  const owner = view.role === "owner";
  const { shown, empty } = splitItems(view.items, grouped);
  const renderItem = (item: (typeof view.items)[number]) => {
    const whole = item.key === WHOLE_KEY;
    return (
      <li key={item.key} className="space-y-2 py-4" data-testid={`share-item-${item.key}`}>
        <h3 className="text-base font-semibold">
          {item.group && !whole ? <span className="mr-1 text-xs font-normal text-muted-foreground">{item.group}</span> : null}
          {item.title}
        </h3>
        {isProposalItem(item) ? (
          <ProposalBody item={item} />
        ) : item.text ? (
          <UntrustedText as="p" className="break-words text-sm leading-relaxed" text={item.text} />
        ) : !whole ? (
          <p className="text-sm text-muted-foreground">(비어 있음)</p>
        ) : (
          <p className="text-xs text-muted-foreground">문서 전체에 대한 의견을 남기는 자리입니다.</p>
        )}
        <CommentThread
          docId={view.doc.id}
          itemKey={item.key}
          itemTitle={item.title}
          comments={grouped.get(item.key) ?? []}
          canComment={view.can.comment}
          max={view.comment_max_chars}
        />
      </li>
    );
  };
  return (
    <div className="space-y-4">
      <Link
        to={owner ? "/projects" : RECEIVED_PATH}
        className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        {owner ? "내 과제" : "공유받은 문서"}
      </Link>
      <Header view={view} />
      {view.can.manage && (
        <section className={card}>
          <ShareManager docId={view.doc.id} memoMax={view.memo_max_chars} />
        </section>
      )}
      {view.items.length > 0 && (
        <section className={`${card} space-y-1`} aria-labelledby="shared-body-title">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="shared-body-title" className="text-lg font-bold tracking-tight">
              본문과 의견
            </h2>
            <p className="text-sm text-muted-foreground" data-testid="comment-count">
              의견 {rows.length}건 · 열린 의견 {openCount(rows)}건
            </p>
          </div>
          <ProblemBanner error={comments.error} onRetry={() => comments.refetch()} />
          <ol className="divide-y">
            {shown.filter((i) => i.key !== WHOLE_KEY).map(renderItem)}
          </ol>
          {empty.length > 0 && (
            <details className="rounded-lg border px-3 py-2" data-testid="empty-items">
              <summary className="min-h-9 cursor-pointer py-1.5 text-sm text-muted-foreground">비어 있는 항목 {empty.length}개 보기</summary>
              <ol className="divide-y">{empty.map(renderItem)}</ol>
            </details>
          )}
          <ol>{shown.filter((i) => i.key === WHOLE_KEY).map(renderItem)}</ol>
        </section>
      )}
    </div>
  );
}
