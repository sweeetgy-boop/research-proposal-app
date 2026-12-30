/** 한 호 — 확정본은 읽기, 고치는 중인 호는 만들기 화면. 어느 쪽인지는 서버의 응답이 정한다.
 *  `?edition=n` 이면 그 판의 확정본이다. */
import * as React from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { ArrowLeft, Pencil } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useAbout, useIssue, useReopen, isMaking, pagesUrl, type Issue } from "./api";
import { Ask } from "@/features/finalReport/Ask";
import { Files } from "./Files";
import { dropKept, useHasKept } from "./kept";
import { Maker } from "./Maker";
import { Pages } from "./Pages";
import { Refused } from "./Unsaved";

function Reopen({ id, version }: { id: string; version: number }) {
  const [asking, setAsking] = React.useState(false);
  const reopen = useReopen(id);
  return (
    <div className="space-y-2">
      {asking ? (
        <Ask label="다시 고치기 확인" yes="다시 고치기" disabled={reopen.isPending} onYes={() => reopen.mutate({ base_version: version })} onNo={() => setAsking(false)}>
          다음 판을 엽니다. 다시 확정할 때까지 다른 사람에게는 지금 판이 보이고, 호수는 그대로입니다.
        </Ask>
      ) : (
        <Button variant="outline" onClick={() => setAsking(true)}>
          <Pencil aria-hidden="true" />
          다시 고치기
        </Button>
      )}
      <Refused error={reopen.error} />
    </div>
  );
}

/** 고치던 사이에 다른 사람이 확정했다 — 쓰던 글은 이 창에 있다 */
function KeptNote({ id }: { id: string }) {
  if (!useHasKept(id)) return null;
  return (
    <Alert variant="warning" role="alert">
      <AlertDescription className="space-y-2">
        <p>
          고치는 사이에 다른 사람이 이 호를 확정했습니다. 저장하지 못한 내용은 이 창에 남아 있습니다. 아래 [다시 고치기]로 다음 판을 열면 이어서 저장할 수 있습니다. 창을 닫거나 로그아웃하면
          사라집니다.
        </p>
        <Button size="sm" variant="outline" onClick={() => dropKept(id)}>
          남은 내용 버리기
        </Button>
      </AlertDescription>
    </Alert>
  );
}

function Reader({ issue, edition, canMake }: { issue: Issue; edition: number | null; canMake: boolean }) {
  const making = isMaking(issue);
  const draft = making && issue.status === "draft";
  // 아직 글이 없으면 보일 쪽도 없다
  const empty = draft && !issue.content;
  const others = Array.from({ length: issue.published }, (_, i) => i + 1).filter((n) => n !== issue.edition);
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold tracking-tight">
          {issue.kind_label} {issue.period_label}
          {issue.number ? ` 제${issue.number}호` : ""}
        </h1>
        {issue.title && <UntrustedText as="p" className="text-lg font-semibold" text={[issue.title, issue.subtitle].filter(Boolean).join(" — ")} />}
        <p className="text-sm text-muted-foreground">
          {issue.range_label}
          {issue.edition > 1 ? ` · ${issue.edition}판` : ""}
        </p>
      </div>
      {draft && (
        <p role="status" className="rounded-lg border p-3 text-sm">
          만드는 중인 호입니다. 이 계정은 보기만 할 수 있습니다. 고치고 확정하는 일은 직원 계정으로 합니다.{empty && " 아직 쓴 글이 없습니다."}
        </p>
      )}
      {making && !draft && canMake && <KeptNote id={issue.id} />}
      {!empty && <Files id={issue.id} edition={edition} />}
      {making && !draft && canMake && <Reopen id={issue.id} version={issue.version} />}
      {!empty && <Pages src={pagesUrl(issue.id, { edition, version: issue.version })} title={`${issue.kind_label} ${issue.period_label} 쪽 보기`} className="mx-auto max-w-4xl" />}
      {others.length > 0 && (
        <p className="flex flex-wrap gap-3 text-sm">
          다른 판:
          {others.map((n) => (
            <Link key={n} to={`?edition=${n}`} className="font-medium text-primary underline underline-offset-4">
              {n}판
            </Link>
          ))}
        </p>
      )}
    </div>
  );
}

export default function IssueScreen() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const edition = Number(params.get("edition")) || null;
  const about = useAbout();
  const issue = useIssue(id, edition);
  const data = issue.data;
  useCrumbTitle(data ? `${data.kind_label} ${data.period_label}` : null);
  return (
    <div className="space-y-4">
      <Link to="/trends/periodicals" className="inline-flex min-h-8 items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground">
        <ArrowLeft className="size-4" aria-hidden="true" />
        주간·월간 목록
      </Link>
      {(issue.isPending || about.isPending) && <SkeletonBlock lines={6} />}
      <ProblemBanner error={issue.error ?? about.error} onRetry={() => void Promise.all([issue.refetch(), about.refetch()])} />
      {data && about.data && (isMaking(data) && data.editable && !edition ? <Maker key={data.id} issue={data} about={about.data} /> : <Reader issue={data} edition={edition} canMake={about.data.can_make} />)}
    </div>
  );
}
