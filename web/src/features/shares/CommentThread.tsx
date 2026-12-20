/** 항목 하나의 의견 (ADR 0103) — 의견 목록(쓴 사람 "나"·"문서 작성자"·"직원 n", 해결 표시)과 [의견 남기기].
 *  고치기는 서버가 허락한 의견(`can_edit` — 자기 의견, 해결 전)만, 지우기는 `can_delete`(자기 의견 또는 문서 주인이 남의
 *  의견을 — 확인 창을 거친다), 해결 표시는 문서 주인(`can_resolve`)만.
 *  입력 칸은 치는 동안 보내지 않는다 — [보내기]·[저장]을 눌렀을 때만. 의견 글은 글자로만 그린다. */
import * as React from "react";
import { CheckCircle2, MessageSquarePlus, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { whenText } from "@/features/notifications/model";
import { cn } from "@/lib/utils";
import { type ShareCommentRow, useAddComment, useDeleteComment, useEditComment, useSetResolved } from "./api";
import { commentProblem } from "./model";

function Composer({
  label,
  initial = "",
  max,
  submitLabel,
  pending,
  onSubmit,
  onCancel,
}: {
  label: string;
  initial?: string;
  max: number;
  submitLabel: string;
  pending: boolean;
  onSubmit: (text: string) => void;
  onCancel: () => void;
}) {
  const [text, setText] = React.useState(initial);
  const [problem, setProblem] = React.useState<string | null>(null);
  const id = React.useId();
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        const bad = commentProblem(text, max);
        setProblem(bad);
        if (!bad) onSubmit(text);
      }}
    >
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <Textarea id={id} value={text} onChange={(e) => setText(e.target.value)} rows={3} aria-invalid={problem ? true : undefined} aria-describedby={`${id}-n`} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" size="sm" disabled={pending}>
          {submitLabel}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          취소
        </Button>
        <span id={`${id}-n`} className={cn("ml-auto text-xs", text.trim().length > max ? "text-destructive" : "text-muted-foreground")}>
          {text.trim().length} / {max}자
        </span>
      </div>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
    </form>
  );
}

function CommentCard({ docId, c, max }: { docId: string; c: ShareCommentRow; max: number }) {
  const edit = useEditComment(docId);
  const remove = useDeleteComment(docId);
  const resolve = useSetResolved(docId);
  const [editing, setEditing] = React.useState(false);
  const [confirming, setConfirming] = React.useState(false);
  return (
    <li className={cn("space-y-1.5 rounded-lg border px-3 py-2", c.resolved ? "bg-muted/40" : "bg-card")} data-testid="share-comment">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span className="font-semibold text-foreground">{c.author_label}</span>
        <span>{whenText(c.created_at)}</span>
        {c.updated_at && c.updated_at !== c.created_at && <span>(고침)</span>}
        {c.resolved && (
          <span className="inline-flex items-center gap-1 rounded-full bg-primary-soft px-2 py-0.5 text-primary-soft-foreground">
            <CheckCircle2 className="size-3.5" aria-hidden="true" />
            해결됨
          </span>
        )}
      </div>
      {editing ? (
        <Composer
          label="의견 고치기"
          initial={c.body}
          max={max}
          submitLabel="저장"
          pending={edit.isPending}
          onCancel={() => setEditing(false)}
          onSubmit={(body) => edit.mutate({ id: c.id, body }, { onSuccess: () => setEditing(false) })}
        />
      ) : (
        <UntrustedText as="p" className="break-words text-sm" text={c.body} />
      )}
      {!editing && (c.can_edit || c.can_delete || c.can_resolve) && (
        <div className="flex flex-wrap gap-1">
          {c.can_edit && (
            <Button size="sm" variant="ghost" onClick={() => setEditing(true)}>
              의견 고치기
            </Button>
          )}
          {c.can_delete && (
            <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => setConfirming(true)}>
              의견 지우기
            </Button>
          )}
          {c.can_resolve && (
            <Button size="sm" variant="outline" disabled={resolve.isPending} onClick={() => resolve.mutate({ id: c.id, resolved: !c.resolved })}>
              {c.resolved ? <RotateCcw aria-hidden="true" /> : <CheckCircle2 aria-hidden="true" />}
              {c.resolved ? "다시 열기" : "해결 표시"}
            </Button>
          )}
        </div>
      )}
      <ProblemBanner error={edit.error ?? remove.error ?? resolve.error} />
      <Dialog
        open={confirming}
        onClose={() => setConfirming(false)}
        title="의견을 지울까요?"
        description={c.mine ? "지운 의견은 되돌릴 수 없습니다." : `${c.author_label}의 의견을 지웁니다. 지운 의견은 되돌릴 수 없고, 쓴 사람의 글은 고치지 않습니다.`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              취소
            </Button>
            <Button
              variant="destructive"
              disabled={remove.isPending}
              onClick={() => remove.mutate(c.id, { onSettled: () => setConfirming(false) })}
            >
              지우기
            </Button>
          </>
        }
      />
    </li>
  );
}

export function CommentThread({
  docId,
  itemKey,
  itemTitle,
  comments,
  canComment,
  max,
}: {
  docId: string;
  itemKey: string;
  itemTitle: string;
  comments: ShareCommentRow[];
  canComment: boolean;
  max: number;
}) {
  const add = useAddComment(docId);
  const [open, setOpen] = React.useState(false);
  return (
    <div className="space-y-2">
      {comments.length > 0 && (
        <ul className="space-y-2" aria-label={`${itemTitle} 의견`}>
          {comments.map((c) => (
            <CommentCard key={c.id} docId={docId} c={c} max={max} />
          ))}
        </ul>
      )}
      {canComment &&
        (open ? (
          <Composer
            label={`${itemTitle} 의견`}
            max={max}
            submitLabel="의견 보내기"
            pending={add.isPending}
            onCancel={() => setOpen(false)}
            onSubmit={(body) => add.mutate({ item_key: itemKey, body }, { onSuccess: () => setOpen(false) })}
          />
        ) : (
          <Button size="sm" variant="ghost" aria-label={`${itemTitle}에 의견 남기기`} onClick={() => setOpen(true)}>
            <MessageSquarePlus aria-hidden="true" />
            의견 남기기
          </Button>
        ))}
      <ProblemBanner error={add.error} />
    </div>
  );
}
