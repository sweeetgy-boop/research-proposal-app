/** 연구동향보고서 — 내 보고서 목록 + 새 보고서(주제 한 줄 + 선택 키워드). 만들기를 눌렀을 때만 서버가 검색·AI 를 부른다.
 *  `?project=<과제 id>` 로 오면 새 보고서를 그 과제 폴더에 단다. 입력 칸은 치는 동안 저장하지 않는다(단추로만 보낸다). */
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { FileSearch, FolderOpen, Newspaper } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { relativeEdited } from "@/features/home/runView";
import { useProject } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";
import { makeReport, useReports, useReportStored, type ReportIn, type TrendRow } from "./api";
import { TrendTabs } from "./TrendTabs";
import { inputProblem, KEYWORD_MAX, parseKeywords, TOPIC_MAX } from "./model";

function NewReportForm({ projectId }: { projectId: string }) {
  const [topic, setTopic] = React.useState("");
  const [keywordText, setKeywordText] = React.useState("");
  const [touched, setTouched] = React.useState(false);
  const project = useProject(projectId);
  const stored = useReportStored();
  const navigate = useNavigate();
  const call = useAiCall((body: ReportIn, signal) => makeReport(body, signal));
  const topicId = React.useId();
  const keywordId = React.useId();
  const keywords = parseKeywords(keywordText);
  const problem = inputProblem(topic, keywords);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem || call.pending) return;
    const out = await call.run({ topic: topic.trim(), keywords, project_id: projectId || null });
    if (out) {
      stored(out.report);
      navigate(`/trends/${out.report.doc_id}`);
    }
  };

  const projectTitle = project.data?.project.title?.trim();
  return (
    <form onSubmit={submit} className="space-y-4 rounded-xl border bg-card p-4 shadow-card" aria-label="새 연구동향보고서">
      <div className="space-y-1.5">
        <Label htmlFor={topicId}>주제</Label>
        <Input
          id={topicId}
          value={topic}
          maxLength={TOPIC_MAX * 2}
          onChange={(e) => setTopic(e.target.value)}
          placeholder="예: 선로 배수 상태 자동 감지"
          aria-describedby={`${topicId}-help`}
          disabled={call.pending}
        />
        <p id={`${topicId}-help`} className="text-xs text-muted-foreground">
          한 줄로 적습니다({TOPIC_MAX}자까지). 누르는 그 시점에 논문·특허·국가 과제·사내 과제를 찾아 초안을 만듭니다.
        </p>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor={keywordId}>키워드 (선택)</Label>
        <Input
          id={keywordId}
          value={keywordText}
          onChange={(e) => setKeywordText(e.target.value)}
          placeholder="예: 배수, 침하, drainage"
          aria-describedby={`${keywordId}-help`}
          disabled={call.pending}
        />
        <p id={`${keywordId}-help`} className="text-xs text-muted-foreground">
          쉼표로 나눕니다(5개, 하나에 {KEYWORD_MAX}자까지). 적으면 자동 검색어 대신 이 낱말로 찾습니다.
        </p>
      </div>
      {projectId && (
        <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
          <FolderOpen className="size-4" aria-hidden="true" />
          <span>
            과제 폴더에 달립니다{projectTitle ? <>: <span className="font-medium text-foreground">{projectTitle}</span></> : ""}
          </span>
        </p>
      )}
      {touched && problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={call.error} />
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="자료 찾기와 AI 작성" />
      <AiCancelledNote show={call.cancelled} />
      {!call.pending && (
        <Button type="submit" disabled={!topic.trim()}>
          <FileSearch aria-hidden="true" />
          보고서 만들기
        </Button>
      )}
    </form>
  );
}

function ReportRow({ row }: { row: TrendRow }) {
  return (
    <li className="rounded-xl border bg-card p-4 shadow-card">
      <Link to={`/trends/${row.doc_id}`} className="break-words text-base font-semibold underline-offset-4 hover:underline focus-visible:underline">
        {row.topic || row.title || "제목 없는 보고서"}
      </Link>
      <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-sm text-muted-foreground">
        {row.searched_at && <span>검색 시각 {row.searched_at}</span>}
        <span>출처 {row.sources}건</span>
        {!row.ai_ok && <span>AI 서술 없음</span>}
        {row.updated_at && <span>{relativeEdited(row.updated_at)}</span>}
      </p>
    </li>
  );
}

export default function TrendList() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const q = useReports();
  const reports = q.data?.reports ?? [];
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">연구동향보고서</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          요약·국내외 연구 동향·주요 특허·사내 관련 과제·시사점·출처 목록으로 된 초안을 만듭니다. 문장마다 출처가 붙고, 출처를 확인하지
          못한 문장은 넣지 않습니다. 자료를 미리 모아 두지 않고 요청한 시점에 찾습니다.
        </p>
      </div>
      <TrendTabs />
      <NewReportForm projectId={projectId} />
      <h2 className="pt-2 text-lg font-semibold">내 보고서</h2>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {q.data && reports.length === 0 && (
        <EmptyState icon={Newspaper} title="아직 만든 보고서가 없습니다" description="위에 주제를 적고 [보고서 만들기]를 누르십시오." />
      )}
      {reports.length > 0 && (
        <ul className="space-y-3" aria-label="내 보고서 목록">
          {reports.map((r) => (
            <ReportRow key={r.doc_id} row={r} />
          ))}
        </ul>
      )}
    </div>
  );
}
