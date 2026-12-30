/** 연구동향보고서 화면 (ADR 0100) — 맨 위 안내(검색 시각·자료원별 건수·뺀 문장 수), 구획 6개, 문장 끝 출처 번호, 출처 목록.
 *  [한글 파일 내려받기]·[다시 만들기](눌렀을 때만 다시 검색)·구획별 [고치기](출처 번호가 없는 문장은 저장되지 않는다).
 *  글은 모두 비신뢰 — 글자로만 그린다. 내부 문서 번호는 서버가 보내지 않는다. */
import * as React from "react";
import { useParams } from "react-router";
import { Download, ExternalLink, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EditorLink } from "@/features/editor/EditorLink";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { askRating } from "@/features/ratings/ask";
import { useAiCall } from "@/lib/useAiCall";
import {
  downloadHwpx,
  refreshReport,
  saveReport,
  useReport,
  useReportStored,
  type TrendReport as Report,
  type TrendSection,
  type TrendSource,
} from "./api";
import { citeMarks, editProblem, foundLine, fromDraft, showMaterials, sourceMeta, toDraft, type DraftSentence } from "./model";

function Cite({ sources }: { sources: number[] }) {
  return (
    <span className="ml-1 whitespace-nowrap text-xs font-semibold text-primary" aria-label={`출처 ${sources.join(", ")}번`}>
      {sources.map((n) => (
        <a key={n} href={`#src-${n}`} className="underline-offset-2 hover:underline focus-visible:underline">
          [{n}]
        </a>
      ))}
    </span>
  );
}

function SectionEditor({
  report,
  section,
  onDone,
}: {
  report: Report;
  section: TrendSection;
  onDone: () => void;
}) {
  const [drafts, setDrafts] = React.useState<DraftSentence[]>(() =>
    toDraft(section.sentences).length ? toDraft(section.sentences) : [{ text: "", sourcesText: "" }],
  );
  const [error, setError] = React.useState<unknown>(null);
  const [saving, setSaving] = React.useState(false);
  const stored = useReportStored();
  const known = report.sources.map((s) => s.n);
  const problem = editProblem(drafts, known);
  const set = (i: number, patch: Partial<DraftSentence>) => setDrafts((ds) => ds.map((d, j) => (j === i ? { ...d, ...patch } : d)));

  const save = async () => {
    if (problem || saving) return;
    setSaving(true);
    setError(null);
    try {
      const out = await saveReport(report.doc_id, report.version, [{ key: section.key, sentences: fromDraft(drafts) }]);
      stored(out.report);
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 rounded-lg border border-dashed p-3" aria-label={`${section.title} 고치기`} role="group">
      <p className="text-xs text-muted-foreground">
        문장마다 출처 번호를 적습니다(쉼표로 여러 개, 아래 출처 목록의 번호). 출처 번호가 없는 문장은 저장되지 않습니다. 글을 비우면 그 문장을
        뺍니다.
      </p>
      {drafts.map((d, i) => (
        <div key={i} className="space-y-1.5">
          <Textarea
            aria-label={`${section.title} 문장 ${i + 1}`}
            value={d.text}
            rows={2}
            onChange={(e) => set(i, { text: e.target.value })}
          />
          <div className="flex flex-wrap items-center gap-2">
            <Input
              aria-label={`${section.title} 문장 ${i + 1} 출처 번호`}
              value={d.sourcesText}
              inputMode="numeric"
              placeholder="출처 번호 예: 1, 3"
              className="w-40"
              onChange={(e) => set(i, { sourcesText: e.target.value })}
            />
            <Button type="button" size="sm" variant="ghost" onClick={() => setDrafts((ds) => ds.filter((_, j) => j !== i))}>
              <Trash2 aria-hidden="true" />
              문장 빼기
            </Button>
          </div>
        </div>
      ))}
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="outline" onClick={() => setDrafts((ds) => [...ds, { text: "", sourcesText: "" }])}>
          <Plus aria-hidden="true" />
          문장 더하기
        </Button>
        <Button type="button" size="sm" onClick={() => void save()} disabled={!!problem || saving}>
          {saving ? "저장하는 중…" : "저장"}
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone}>
          취소
        </Button>
      </div>
    </div>
  );
}

function MaterialList({ items }: { items: TrendSource[] }) {
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm" aria-label="찾은 자료">
      {items.map((m) => (
        <li key={m.n} className="break-words">
          {m.title}
          <span className="text-muted-foreground"> — {sourceMeta(m)}</span>
        </li>
      ))}
    </ul>
  );
}

function EditButton({ title, onEdit }: { title: string; onEdit: () => void }) {
  return (
    <Button type="button" size="sm" variant="ghost" onClick={onEdit} aria-label={`${title} 고치기`}>
      <Pencil aria-hidden="true" />
      고치기
    </Button>
  );
}

function SectionBody({
  report,
  section,
  showTitle,
  editing,
  onEdit,
  onDone,
}: {
  report: Report;
  section: TrendSection;
  showTitle: boolean;
  editing: boolean;
  onEdit: () => void;
  onDone: () => void;
}) {
  return (
    <div className="space-y-2" data-testid={`trend-section-${section.key}`}>
      {showTitle && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base font-semibold">{section.title}</h3>
          {report.editable && !editing && section.status !== "no_material" && <EditButton title={section.title} onEdit={onEdit} />}
        </div>
      )}
      {editing ? (
        <SectionEditor report={report} section={section} onDone={onDone} />
      ) : section.sentences.length > 0 ? (
        <ul className="space-y-2">
          {section.sentences.map((s, i) => (
            <li key={i} className="break-words leading-relaxed">
              <span aria-hidden="true" className="mr-1 text-muted-foreground">
                ○
              </span>
              {s.text}
              <Cite sources={s.sources} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">{section.status_label ?? "근거가 확인된 내용이 없습니다"}</p>
      )}
      {!editing && showMaterials(report, section) && section.materials.length > 0 && <MaterialList items={section.materials} />}
    </div>
  );
}

function SourceList({ sources }: { sources: TrendSource[] }) {
  if (sources.length === 0) return <p className="text-sm text-muted-foreground">본문에서 인용한 자료가 없습니다.</p>;
  return (
    <ol className="space-y-2 text-sm" aria-label="출처 목록">
      {sources.map((s) => (
        <li key={s.n} id={`src-${s.n}`} className="break-words scroll-mt-24">
          <span className="font-semibold tabular-nums">{citeMarks([s.n])}</span> {s.title}
          <span className="text-muted-foreground"> — {sourceMeta(s)}</span>
          {s.url && (
            <a
              href={s.url}
              target="_blank"
              rel="noopener noreferrer"
              className="ml-2 inline-flex items-center gap-0.5 text-primary underline-offset-2 hover:underline"
            >
              원문
              <ExternalLink className="size-3" aria-hidden="true" />
              <span className="sr-only">(새 창)</span>
            </a>
          )}
        </li>
      ))}
    </ol>
  );
}

function ReportView({ report }: { report: Report }) {
  const [editing, setEditing] = React.useState<string | null>(null);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);
  const { toast } = useToast();
  const stored = useReportStored();
  const refresh = useAiCall((_: void, signal) => refreshReport(report.doc_id, report.version, signal));
  useCrumbTitle(report.topic || null);

  const download = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      const out = await downloadHwpx(report.doc_id);
      const url = URL.createObjectURL(out.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = out.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      askRating({ source: "doc", id: report.doc_id });
      toast(`${out.filename} 을 내려받았습니다.`, "success");
    } catch (e) {
      setDownloadError(e);
    } finally {
      setDownloading(false);
    }
  };

  const remake = async () => {
    const out = await refresh.run(undefined);
    if (out) {
      setEditing(null);
      stored(out.report);
    }
  };

  const byKey = new Map(report.sections.map((s) => [s.key, s]));
  const single = (part: { sections: string[] }) => part.sections.length === 1;
  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <Eyebrow>연구동향보고서</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">{report.topic || report.title}</h1>
        {report.keywords.length > 0 && <p className="text-sm text-muted-foreground">키워드: {report.keywords.join(", ")}</p>}
        <div className="flex flex-wrap gap-2">
          <Button type="button" onClick={() => void download()} disabled={downloading}>
            <Download aria-hidden="true" />
            {downloading ? "만드는 중…" : "한글 파일 내려받기"}
          </Button>
          {report.editable && !refresh.pending && (
            <Button type="button" variant="outline" onClick={() => void remake()}>
              <RefreshCw aria-hidden="true" />
              다시 만들기
            </Button>
          )}
          {report.editable && !refresh.pending && !editing && <EditorLink docRef={report.doc_id} />}
        </div>
        <AiWaiting pending={refresh.pending} elapsed={refresh.elapsed} onCancel={refresh.cancel} what="다시 찾기와 AI 작성" />
        <AiCancelledNote show={refresh.cancelled} />
        <ProblemBanner error={refresh.error ?? downloadError} />
        {report.editable && report.edited && (
          <p className="text-xs text-muted-foreground">[다시 만들기]를 누르면 지금 다시 찾은 자료로 새 초안이 됩니다. 고친 문장은 이전 버전에 남습니다.</p>
        )}
      </div>

      <Alert role="status" aria-label="이 보고서의 자료">
        <AlertDescription className="space-y-1">
          <p className="font-medium text-foreground">{report.notice}</p>
          {report.search && (
            <>
              <p>자료원별 건수: {foundLine(report)}</p>
              <p>{report.search.live_label}</p>
              {report.search.queries.length > 0 && <p className="break-words">검색어: {report.search.queries.join(", ")}</p>}
            </>
          )}
          {report.dropped_notice && <p data-testid="trend-dropped">{report.dropped_notice}</p>}
        </AlertDescription>
      </Alert>
      {report.ai?.notice && (
        <Alert variant="warning" role="alert">
          <AlertDescription>{report.ai.notice}</AlertDescription>
        </Alert>
      )}

      {report.parts.map((part) => (
        <section key={part.key} aria-labelledby={`part-${part.key}`} className="space-y-3 rounded-xl border bg-card p-4 shadow-card">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id={`part-${part.key}`} className="text-lg font-semibold">
              {part.title}
            </h2>
            {single(part) && report.editable && editing !== part.sections[0] && byKey.get(part.sections[0]!)?.status !== "no_material" && (
              <EditButton title={byKey.get(part.sections[0]!)?.title ?? part.title} onEdit={() => setEditing(part.sections[0]!)} />
            )}
          </div>
          {part.key === "sources" ? (
            <SourceList sources={report.sources} />
          ) : (
            part.sections.map((key) => {
              const section = byKey.get(key);
              if (!section) return null;
              return (
                <SectionBody
                  key={key}
                  report={report}
                  section={section}
                  showTitle={part.sections.length > 1}
                  editing={editing === key}
                  onEdit={() => setEditing(key)}
                  onDone={() => setEditing(null)}
                />
              );
            })
          )}
        </section>
      ))}
    </div>
  );
}

export default function TrendReport() {
  const { id = "" } = useParams();
  const q = useReport(id);
  if (q.isPending) return <SkeletonBlock lines={8} />;
  if (q.error || !q.data) return <ProblemBanner error={q.error ?? new Error("보고서를 찾을 수 없습니다.")} onRetry={() => q.refetch()} />;
  return <ReportView report={q.data.report} />;
}
