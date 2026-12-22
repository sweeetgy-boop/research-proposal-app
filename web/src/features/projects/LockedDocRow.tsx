/** 잠긴 문서 한 줄 (ADR 0108) — 제목·종류 이름·"잠김"과 안내만 보이고 [열기] 대신 [지우기]만 있다.
 *  더 새 버전에서 만든 문서라 지금 버전은 열지 않는다(읽기·고치기·내려받기 모두 서버가 막는다).
 *  제목은 사용자·AI 글일 수 있어 글자로만 그린다. */
import * as React from "react";
import { Lock, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LOCKED_NOTE } from "@/lib/lockedDoc";
import { ProblemBanner } from "@/components/ProblemBanner";
import { relativeEdited } from "@/features/home/runView";
import { useDeleteDoc } from "./api";
import { LOCKED_LABEL, UNKNOWN_KIND, type FolderDoc } from "./model";

export function LockedDocRow({ doc }: { doc: FolderDoc }) {
  const remove = useDeleteDoc();
  const [confirming, setConfirming] = React.useState(false);
  const kind = doc.kind_label || UNKNOWN_KIND;
  const title = doc.title?.trim() || "제목 미정";
  return (
    <li data-locked="true" className="space-y-2 rounded-lg border border-dashed bg-muted/40 px-3 py-2.5">
      <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1 basis-48">
          <p className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-md bg-muted px-2 py-0.5 text-xs font-semibold">{kind}</span>
            <span className="inline-flex items-center gap-1 rounded-md bg-apricot px-2 py-0.5 text-xs font-semibold text-apricot-foreground">
              <Lock className="size-3.5" aria-hidden="true" />
              {LOCKED_LABEL}
            </span>
          </p>
          <p className="mt-1 break-words text-sm font-medium">{title}</p>
          {doc.updated_at && <p className="text-xs text-muted-foreground">{relativeEdited(doc.updated_at)}</p>}
        </div>
        {!confirming && (
          <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(true)} aria-label={`잠긴 문서 지우기 — ${title}`}>
            <Trash2 aria-hidden="true" />
            지우기
          </Button>
        )}
      </div>
      <p className="break-words text-xs text-muted-foreground">{doc.lock_message?.trim() || LOCKED_NOTE}</p>
      {confirming && (
        <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="잠긴 문서 지우기 확인">
          <span className="min-w-0 flex-1 basis-48">이 문서를 지웁니다. 되돌릴 수 없습니다.</span>
          <Button type="button" variant="destructive" size="sm" disabled={remove.isPending} onClick={() => remove.mutate(doc.doc_id)}>
            지우기
          </Button>
          <Button type="button" variant="outline" size="sm" onClick={() => setConfirming(false)}>
            취소
          </Button>
        </div>
      )}
      <ProblemBanner error={remove.error} />
    </li>
  );
}
