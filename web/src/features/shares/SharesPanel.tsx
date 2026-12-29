/** 과제 폴더의 "문서 공유와 의견" 패널 (ADR 0103) — 이 과제의 작업 문서(켜져 있으면 제안서도, ADR 0128)마다 공유 건수·열린 의견 수와 [공유·의견] 단추.
 *  건수는 과제 응답에 서버가 더한 칸(`project.shares`)을 읽는다(따로 부르지 않는다). 공유 관리·의견은 문서 화면에서 한다. */
import { Link } from "react-router";
import { MessageSquareText, Share2 } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { useServerFeatures } from "@/app/useFeatures";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  docPath,
  NO_DOCS_NOTE,
  NO_DOCS_NOTE_WITH_PROPOSALS,
  PANEL_NOTE,
  PANEL_NOTE_WITH_PROPOSALS,
  PANEL_TITLE,
  proposalDocs,
  proposalsOn,
  summaryOf,
  summaryText,
  workDocs,
} from "./model";

export default function SharesPanel({ project }: { project: ProjectRef }) {
  const titleId = `shares-panel-${project.id}`;
  const proposals = proposalsOn(useServerFeatures());
  const docs = proposals ? [...proposalDocs(project), ...workDocs(project)] : workDocs(project);
  return (
    <section className="space-y-3" aria-labelledby={titleId} data-testid="shares-panel">
      <div className="space-y-1">
        <h2 id={titleId} className="flex items-center gap-2 text-lg font-bold tracking-tight">
          <Share2 className="size-5" aria-hidden="true" />
          {PANEL_TITLE}
        </h2>
        <p className="text-sm text-muted-foreground">{proposals ? PANEL_NOTE_WITH_PROPOSALS : PANEL_NOTE}</p>
      </div>
      {docs.length === 0 ? (
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">{proposals ? NO_DOCS_NOTE_WITH_PROPOSALS : NO_DOCS_NOTE}</p>
      ) : (
        <ul className="divide-y rounded-lg border">
          {docs.map((doc) => {
            const summary = summaryOf(project, doc.doc_id);
            const name = doc.title?.trim() || doc.kind_label || "문서";
            return (
              <li key={doc.doc_id} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="break-words text-sm font-medium">{name}</p>
                  <p className="text-xs text-muted-foreground">
                    {doc.kind_label ? `${doc.kind_label} · ` : ""}
                    {summaryText(summary)}
                  </p>
                </div>
                <Link
                  to={docPath(doc.doc_id)}
                  aria-label={`${name} 공유·의견`}
                  className={cn(buttonVariants({ variant: "outline", size: "sm" }), "shrink-0")}
                >
                  <MessageSquareText aria-hidden="true" />
                  공유·의견
                  {summary.open_comments > 0 && (
                    <span className="rounded-full bg-primary-soft px-1.5 text-xs text-primary-soft-foreground">{summary.open_comments}</span>
                  )}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
