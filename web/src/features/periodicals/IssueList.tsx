/** 주간·월간 정기 보고서 — 지난 호의 표지 목록(로그인한 모두)과 새 호 만들기(서버가 만들 수 있다고 한 사람만). */
import * as React from "react";
import { Link, useNavigate } from "react-router";
import { BookOpen, Plus } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { TrendTabs } from "@/features/trends/TrendTabs";
import { useAbout, useIssues, useOpenIssue, usePeriods, type About, type BrokenRow, type Kind, type Row } from "./api";
import { CoverArt } from "./CoverArt";
import { NotifyMe, Schedule } from "./Schedule";

function NewIssue({ about }: { about: About }) {
  const [kind, setKind] = React.useState<Kind>(about.kinds[0]?.id ?? "weekly");
  const [picked, setPicked] = React.useState("");
  const periods = usePeriods(kind, true);
  const open = useOpenIssue();
  const navigate = useNavigate();
  const uid = React.useId();
  const rows = periods.data ?? [];
  const period = rows.find((p) => p.id === picked) ?? rows[0];
  const go = async () => {
    if (!period) return;
    if (period.exists) return void navigate(`/trends/periodicals/${period.id}`);
    const issue = await open.mutateAsync({ kind, day: period.start }).catch(() => null);
    if (issue) navigate(`/trends/periodicals/${issue.id}`);
  };
  return (
    <Card className="space-y-3 p-4 sm:p-5">
      <h2 className="text-lg font-bold">새 호 만들기</h2>
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr_auto] sm:items-end">
        <div className="space-y-1.5">
          <Label htmlFor={`${uid}-kind`}>종류</Label>
          <Select
            id={`${uid}-kind`}
            value={kind}
            onChange={(e) => {
              setKind(e.target.value as Kind);
              setPicked("");
            }}
          >
            {about.kinds.map((k) => (
              <option key={k.id} value={k.id}>
                {k.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${uid}-period`}>기간</Label>
          <Select id={`${uid}-period`} value={period?.id ?? ""} disabled={!rows.length} onChange={(e) => setPicked(e.target.value)}>
            {rows.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label} ({p.range_label}){p.exists ? " — 이미 있음" : p.over ? "" : " — 오늘 기준"}
              </option>
            ))}
          </Select>
        </div>
        <Button disabled={!period || open.isPending} onClick={() => void go()}>
          {!period?.exists && <Plus aria-hidden="true" />}
          {period?.exists ? "있는 호 열기" : "이 기간으로 시작"}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">끝난 기간만 고를 수 있습니다. 이달은 마지막 날에만 고를 수 있습니다. 시작해도 자료 찾기와 글쓰기는 다음 화면에서 단추를 눌러야 합니다.</p>
      {period && !period.over && !period.exists && (
        <p className="text-sm font-medium">아직 끝나지 않은 달입니다. 표지와 마지막 쪽에 “○월 ○일 오전 기준”처럼 만든 때를 적습니다. 달이 끝난 뒤 자료를 다시 찾아 보충할 수 있습니다.</p>
      )}
      <ProblemBanner error={periods.error ?? open.error} />
    </Card>
  );
}

function IssueCard({ row }: { row: Row }) {
  const name = [row.kind_label, row.period_label].join(" ");
  return (
    <li>
      <Link to={`/trends/periodicals/${row.id}`} className="group block space-y-2 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring">
        <CoverArt src={row.cover} label={name} title={row.title} className="shadow-card transition-shadow group-hover:shadow-pop" />
        <span className="block space-y-1">
          <span className="block font-semibold leading-snug underline-offset-4 group-hover:underline">
            {name}
            {row.number ? ` 제${row.number}호` : ""}
          </span>
          <span className="block text-sm text-muted-foreground">{row.range_label}</span>
          {row.working && <Badge variant="warning">{row.published ? "다시 고치는 중" : row.scheduled ? "자동으로 만든 초안" : "만드는 중"}</Badge>}
          {row.working === undefined && row.status === "draft" && <Badge variant="warning">확정 전 초안</Badge>}
        </span>
      </Link>
    </li>
  );
}

export default function IssueList() {
  const about = useAbout();
  const list = useIssues();
  const [kind, setKind] = React.useState<Kind | "">("");
  const maker = about.data?.can_make ? about.data : null;
  const notify = about.data && !about.data.can_make ? about.data.notify : undefined;
  const rows = list.data ?? [];
  const broken = rows.filter((r): r is BrokenRow => r.unreadable === true);
  const issues = rows.filter((r): r is Row => !r.unreadable);
  const shown = issues.filter((r) => !kind || r.kind === kind);
  const kinds = [...new Map(issues.map((r) => [r.kind, r.kind_label]))];
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">연구동향보고서</h1>
        <p className="mt-1 text-sm text-muted-foreground">매주·매달 같은 모양으로 내는 철도 연구 소식입니다. 확정한 호는 로그인한 누구나 읽고 내려받을 수 있습니다.</p>
      </div>
      <TrendTabs />
      <ProblemBanner error={about.error} onRetry={() => void about.refetch()} />
      {maker && <NewIssue about={maker} />}
      {maker && <Schedule issues={rows.map((r) => r.id)} />}
      {notify !== undefined && <NotifyMe on={notify} />}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">지난 호</h2>
        {kinds.length > 1 && (
          <div role="group" aria-label="종류로 거르기" className="flex gap-1">
            {[["", "모두"] as const, ...kinds].map(([id, label]) => (
              <Button key={id} size="sm" variant={kind === id ? "secondary" : "ghost"} aria-pressed={kind === id} onClick={() => setKind(id)}>
                {label}
              </Button>
            ))}
          </div>
        )}
      </div>
      {list.isPending && <SkeletonBlock lines={4} />}
      <ProblemBanner error={list.error} onRetry={() => void list.refetch()} />
      {broken.length > 0 && (
        <p role="status" className="text-sm text-destructive">
          읽지 못한 호가 {broken.length}개 있습니다. 관리자에게 알려 주십시오.
        </p>
      )}
      {list.data && shown.length === 0 && (
        <EmptyState icon={BookOpen} title="아직 나온 호가 없습니다" description={maker ? "위에서 기간을 골라 첫 호를 만들어 보십시오." : "확정한 호가 나오면 여기에 보입니다."} />
      )}
      {shown.length > 0 && (
        <ul aria-label="지난 호 목록" className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 lg:grid-cols-5">
          {shown.map((r) => (
            <IssueCard key={r.id} row={r} />
          ))}
        </ul>
      )}
    </div>
  );
}
