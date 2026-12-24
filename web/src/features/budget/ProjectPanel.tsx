/** 과제 폴더의 "예상 연구비(안)" 패널 (ADR 0115) — 그 과제의 제안서마다 산출내역을 쓰거나 열고, 두 금액
 *  (실제 소요예산·총계)과 본문 금액 상태를 보인다. 산출내역은 제안서 하나에 하나다. */
import * as React from "react";
import { Link, useNavigate } from "react-router";
import { Calculator } from "lucide-react";
import type { DocRef, ProjectRef } from "@/app/feature";
import { LockedNotice } from "@/components/LockedNotice";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button, buttonVariants } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { useOpenForRun, useRunBudget } from "./api";
import { editorPath, proposals, SHOWN_NAME } from "./model";

function ProposalRow({ doc }: { doc: DocRef }) {
  const q = useRunBudget(doc.doc_id);
  const open = useOpenForRun();
  const navigate = useNavigate();
  const brief = q.data?.budget ?? null;
  const locked = q.data?.locked;
  const start = async () => {
    const out = await open.mutateAsync(doc.doc_id).catch(() => null);
    if (out) void navigate(editorPath(out.budget.doc_id));
  };
  return (
    <li className="space-y-2 rounded-lg border p-3" data-testid="budget-proposal">
      <p className="break-words text-sm font-medium">{doc.title || "제목 없는 제안서"}</p>
      {q.isPending ? (
        <SkeletonBlock lines={2} />
      ) : brief ? (
        <>
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <div className="min-w-0">
              <dt className="break-keep text-xs text-muted-foreground">{brief.net.title}</dt>
              <dd className="font-semibold tabular-nums" data-testid="panel-net">
                {brief.net.text}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="break-keep text-xs text-muted-foreground">{brief.gross.title}</dt>
              <dd className="font-semibold tabular-nums" data-testid="panel-gross">
                {brief.gross.text}
              </dd>
            </div>
          </dl>
          <p className={cn("text-xs", brief.body.state === "differs" ? "font-medium text-destructive" : "text-muted-foreground")} data-testid="panel-body">
            {brief.body.message}
          </p>
          <Link to={editorPath(brief.doc_id)} className={buttonVariants({ variant: "outline", size: "sm" })}>
            <Calculator aria-hidden="true" />
            산출내역 열기
          </Link>
        </>
      ) : locked ? (
        <LockedNotice detail={locked.lock_message} />
      ) : (
        <>
          {!q.error && <p className="text-xs text-muted-foreground">아직 산출내역이 없습니다.</p>}
          <Button type="button" variant="outline" size="sm" disabled={open.isPending} onClick={() => void start()}>
            <Calculator aria-hidden="true" />
            {open.isPending ? "여는 중…" : "산출내역 쓰기"}
          </Button>
        </>
      )}
      <ProblemBanner error={q.error ?? open.error} />
    </li>
  );
}

export default function ProjectPanel({ project }: { project: ProjectRef }) {
  const titleId = `budget-panel-${project.id}`;
  const list = React.useMemo(() => proposals(project), [project]);
  return (
    <section className="space-y-3" aria-labelledby={titleId}>
      <div className="space-y-1">
        <h2 id={titleId} className="text-base font-semibold">
          {SHOWN_NAME}
        </h2>
        <p className="text-sm text-muted-foreground">
          비목별 산출내역을 적으면 합계를 계산해 제안서 본문 "소요예산(추정액)" 칸에 넣습니다. 내부인건비는 미지급이라 실제 소요예산과 총계를 나눠 보입니다.
        </p>
      </div>
      {list.length === 0 ? (
        <p className="text-sm text-muted-foreground">제안서가 있어야 쓸 수 있습니다.</p>
      ) : (
        <ul className="space-y-2">
          {list.map((doc) => (
            <ProposalRow key={doc.doc_id} doc={doc} />
          ))}
        </ul>
      )}
    </section>
  );
}
