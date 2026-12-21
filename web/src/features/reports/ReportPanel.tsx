/** 과제 폴더 패널 "보고서" — 붙인 보고서마다 중간 보고서/완료 보고서를 고르거나 바꾸고, 새 보고서를 붙일 때 반드시 고른다.
 *  고른 값은 그 문서에 남고 연구과제 홍보문이 중간·종료 자료를 고를 때 쓴다. 고르지 않은 기존 보고서는 "고르지 않음"으로 보인다. */
import * as React from "react";
import { FilePlus2, Pencil } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { SkeletonBlock } from "@/components/ui/skeleton";
import {
  createReport,
  EMPTY_REPORT,
  hasContent,
  PHASES,
  savePhase,
  saveValues,
  textsFrom,
  useReport,
  useReportForm,
  useReportStored,
  valuesFrom,
  type ReportDoc,
  type ReportPhase,
} from "./api";

function PhaseRow({ docId, projectId }: { docId: string; projectId: string }) {
  const q = useReport(docId);
  const stored = useReportStored(projectId);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const gid = React.useId();
  const [editing, setEditing] = React.useState(false);
  const doc = q.data?.doc;
  const current = doc?.content?.report_phase;
  const pick = async (phase: ReportPhase) => {
    if (!doc || busy || phase === current) return;
    setBusy(true);
    setError(null);
    try {
      stored((await savePhase(doc, phase)).doc);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  if (q.isPending) return <SkeletonBlock lines={1} />;
  return (
    <li className="space-y-1 rounded-lg border p-3">
      <fieldset>
        <legend className="break-words text-sm font-medium">{doc?.title || "제목 없는 보고서"}</legend>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {PHASES.map((p) => (
            <label key={p.key} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name={`${gid}-phase`}
                className="size-4 accent-primary"
                checked={current === p.key}
                disabled={busy || !doc}
                onChange={() => void pick(p.key)}
              />
              {p.label}
            </label>
          ))}
          {!current && <span className="text-xs text-muted-foreground">아직 고르지 않음</span>}
        </div>
      </fieldset>
      {doc && !hasContent(doc.content) && (
        <p className="text-xs text-muted-foreground" data-testid="report-empty">
          {EMPTY_REPORT}
        </p>
      )}
      {doc && (editing ? <ContentEditor doc={doc} projectId={projectId} onDone={() => setEditing(false)} /> : (
        <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(true)} aria-label={`${doc.title || "보고서"} 내용 넣기·고치기`}>
          <Pencil aria-hidden="true" />
          내용 넣기·고치기
        </Button>
      ))}
      <ProblemBanner error={q.error ?? error} />
    </li>
  );
}

/** 보고서 칸별 글 — 서식(별지 제6호) 항목 목록 그대로. 치는 동안 저장하지 않고 [저장]에서 한 번 */
function ContentEditor({ doc, projectId, onDone }: { doc: ReportDoc; projectId: string; onDone: () => void }) {
  const form = useReportForm(true);
  const stored = useReportStored(projectId);
  const sections = form.data ?? [];
  const [texts, setTexts] = React.useState<Record<string, string> | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const id = React.useId();
  const shown = texts ?? textsFrom(sections, (doc.content?.values ?? {}) as Record<string, unknown>);
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const out = await saveValues(doc, valuesFrom(sections, shown, (doc.content?.values ?? {}) as Record<string, unknown>));
      stored(out.doc);
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };
  if (form.isPending) return <SkeletonBlock lines={3} />;
  return (
    <div role="group" aria-label={`${doc.title || "보고서"} 내용`} className="space-y-3 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">보고서 한글 파일의 칸별 글을 옮겨 붙입니다. 문단 칸은 한 줄에 한 문단입니다.</p>
      {sections.map((s) => (
        <div key={s.key} className="space-y-1">
          <Label htmlFor={`${id}-${s.key}`}>{s.title}</Label>
          {s.kind === "paragraphs" ? (
            <Textarea id={`${id}-${s.key}`} rows={3} value={shown[s.key] ?? ""} onChange={(e) => setTexts({ ...shown, [s.key]: e.target.value })} />
          ) : (
            <Input id={`${id}-${s.key}`} value={shown[s.key] ?? ""} onChange={(e) => setTexts({ ...shown, [s.key]: e.target.value })} />
          )}
        </div>
      ))}
      <ProblemBanner error={form.error ?? error} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" onClick={() => void save()} disabled={saving || sections.length === 0}>
          {saving ? "저장하는 중…" : "저장"}
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone}>
          취소
        </Button>
      </div>
    </div>
  );
}

function Attach({ projectId }: { projectId: string }) {
  const [title, setTitle] = React.useState("");
  const [phase, setPhase] = React.useState<ReportPhase | null>(null);
  const [touched, setTouched] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const stored = useReportStored(projectId);
  const id = React.useId();
  const problem = phase ? null : "중간 보고서인지 완료 보고서인지 고르십시오.";
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (problem || busy || !phase) return;
    setBusy(true);
    setError(null);
    try {
      const out = await createReport(projectId, title.trim() || PHASES.find((p) => p.key === phase)!.label, phase);
      stored(out.doc);
      setTitle("");
      setPhase(null);
      setTouched(false);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="space-y-2 border-t pt-3" aria-label="보고서 붙이기">
      <fieldset>
        <legend className="text-sm font-medium">보고서 종류 (필수)</legend>
        <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
          {PHASES.map((p) => (
            <label key={p.key} className="flex items-center gap-2 text-sm">
              <input type="radio" name={`${id}-new`} className="size-4 accent-primary" checked={phase === p.key} onChange={() => setPhase(p.key)} disabled={busy} />
              {p.label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="space-y-1">
        <Label htmlFor={`${id}-title`}>보고서 이름</Label>
        <Input id={`${id}-title`} value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} placeholder="비우면 고른 종류 이름" disabled={busy} />
      </div>
      {touched && problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <Button type="submit" variant="outline" size="sm" disabled={busy}>
        <FilePlus2 aria-hidden="true" />
        보고서 붙이기
      </Button>
    </form>
  );
}

export default function ReportPanel({ project }: { project: ProjectRef }) {
  const reports = (project.documents ?? []).filter((d) => d.kind === "report");
  return (
    <section aria-labelledby={`reports-${project.id}`} className="space-y-3">
      <div>
        <h2 id={`reports-${project.id}`} className="text-lg font-bold tracking-tight">
          보고서 (중간·완료)
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          연구완료(중간) 보고서는 중간과 완료가 같은 서식입니다. 보고서마다 중간 보고서인지 완료 보고서인지 골라 두면 연구과제 홍보문이 중간·종료 자료로 씁니다.
        </p>
      </div>
      {reports.length > 0 && (
        <ul className="space-y-2" aria-label="붙인 보고서">
          {reports.map((d) => (
            <PhaseRow key={d.doc_id} docId={d.doc_id} projectId={project.id} />
          ))}
        </ul>
      )}
      <Attach projectId={project.id} />
    </section>
  );
}
