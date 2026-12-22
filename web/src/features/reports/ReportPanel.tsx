/** 과제 폴더 패널 "보고서" — 붙인 보고서마다 중간 보고서/완료 보고서를 고르거나 바꾸고, 새 보고서를 붙일 때 반드시 고른다.
 *  고른 값은 그 문서에 남고 연구과제 홍보문이 중간·종료 자료를 고를 때 쓴다. 고르지 않은 기존 보고서는 "고르지 않음"으로 보인다.
 *  한글 파일 올리기(ADR 0110): 연구완료(중간) 보고서 한글 파일을 올리면 서버가 칸을 읽어 채운다 — 읽은 칸·못 읽은 칸·길어서 비운 칸을
 *  보이고 [내용 넣기·고치기]로 이어진다. 칸별 붙여넣기는 그대로 쓸 수 있다. 올린 글은 글자로만 그린다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FilePlus2, FileUp, Lock, Pencil } from "lucide-react";
import type { DocRef, ProjectRef } from "@/app/feature";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { isLockedDoc, LOCKED_NOTE } from "@/lib/lockedDoc";
import { useAiCall } from "@/lib/useAiCall";
import {
  CANCELLED,
  countsLine,
  createReport,
  EMPTY_REPORT,
  hasAnyValue,
  hasContent,
  LATE_REFRESH_MS,
  MAX_UPLOAD_BYTES,
  PHASES,
  reportKeys,
  reuploadReport,
  savePhase,
  saveValues,
  textsFrom,
  TOO_BIG,
  uploadChecks,
  uploadMarks,
  uploadReport,
  useReport,
  useReportForm,
  useReportStored,
  useUploadResult,
  useUploadStored,
  valuesFrom,
  type ReportDoc,
  type ReportPhase,
  type UploadItem,
  type UploadView,
} from "./api";

const FILE_INPUT = "block w-full min-w-0 text-sm file:mr-3 file:rounded-md file:border file:bg-card file:px-3 file:py-2 file:text-sm";

function ItemList({ title, items }: { title: string; items: UploadItem[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <p className="text-xs font-medium">{title}</p>
      <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
        {items.map((it) => (
          <li key={it.key} className="break-words">
            {it.title}
            {it.reason ? ` — ${it.reason}` : ""}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 올린 파일을 읽은 결과 — 건수 한 줄 + (펼치면) 칸별 목록 */
function UploadResult({ view, open: initial }: { view: UploadView; open: boolean }) {
  const [open, setOpen] = React.useState(initial);
  const check = view.check ?? [];
  const some = view.not_read.length + view.too_long.length + view.read.length + check.length > 0;
  return (
    <div role="status" data-testid="report-upload-result" className="space-y-1.5 rounded-lg bg-muted/50 p-2.5">
      <p className="text-sm">
        <span className="font-medium">올린 한글 파일</span> — {countsLine(view.counts)}
      </p>
      {view.guide_notice && <p className="text-xs font-medium">{view.guide_notice}</p>}
      {view.phase_notice && <p className="text-xs text-muted-foreground">{view.phase_notice}</p>}
      {view.truncated && <p className="text-xs text-muted-foreground">파일의 글이 길어 뒷부분은 읽지 않았습니다.</p>}
      {some && (
        <Button type="button" variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "칸별 결과 접기" : "칸별 결과 보기"}
        </Button>
      )}
      {open && (
        <div className="space-y-1.5">
          <ItemList title="확인할 칸" items={check} />
          <ItemList title="못 읽은 칸" items={view.not_read} />
          <ItemList title="길어서 비운 칸" items={view.too_long} />
          <ItemList title="읽은 칸" items={view.read} />
        </div>
      )}
    </div>
  );
}

/** 파일 고르기 → 올리기. 올리는 동안 표시와 [취소]. 실패 문구는 서버가 준다(서식 아님·빈 양식·너무 큼·읽지 못함) */
function useUpload<A>(send: (args: A, signal: AbortSignal) => Promise<void>) {
  const call = useAiCall(send);
  const [local, setLocal] = React.useState<string | null>(null);
  const start = async (file: File | null, args: A) => {
    setLocal(null);
    call.reset();
    if (!file) return setLocal("올릴 한글 파일을 고르십시오.");
    if (file.size > MAX_UPLOAD_BYTES) return setLocal(TOO_BIG);
    await call.run(args);
  };
  return { start, cancel: call.cancel, pending: call.pending, error: call.error, cancelled: call.cancelled, local, clear: () => setLocal(null) };
}

/** 취소 뒤 목록 다시 부르기 — 지금 한 번, 몇 초 뒤 두 번 더(서버가 이미 받았으면 문서가 늦게 생긴다) */
function useRefreshAfterCancel(projectId: string) {
  const refresh = useReportStored(projectId);
  const timers = React.useRef<number[]>([]);
  React.useEffect(() => () => timers.current.forEach((t) => window.clearTimeout(t)), []);
  return () => {
    refresh();
    timers.current.push(...LATE_REFRESH_MS.map((ms) => window.setTimeout(() => refresh(), ms)));
  };
}

function Waiting({ onCancel }: { onCancel: () => void }) {
  return (
    <div role="status" className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <span>파일을 읽는 중…</span>
      <Button type="button" variant="outline" size="sm" onClick={onCancel}>
        취소
      </Button>
    </div>
  );
}

/** 있는 보고서에 다시 올리기 — 적힌 내용이 있으면 덮어쓰기 전에 확인을 받는다 */
function Reupload({ doc, projectId, onDone }: { doc: ReportDoc; projectId: string; onDone: () => void }) {
  const stored = useUploadStored(projectId);
  const [file, setFile] = React.useState<File | null>(null);
  const [asking, setAsking] = React.useState(false);
  const id = React.useId();
  const up = useUpload<File>(async (f, signal) => {
    stored(await reuploadReport(doc, f, signal));
    setFile(null);
    onDone();
  });
  const refresh = useRefreshAfterCancel(projectId);
  // 취소해도 서버가 이미 받았을 수 있다 — 목록을 다시 불러 실제 상태를 보인다
  const stop = () => {
    up.cancel();
    refresh();
  };
  const go = () => {
    setAsking(false);
    void up.start(file, file as File);
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (up.pending) return;
    if (file && hasAnyValue(doc.content)) return setAsking(true);
    go();
  };
  return (
    <form onSubmit={submit} className="space-y-2 rounded-lg border border-dashed p-3" aria-label={`${doc.title || "보고서"} 한글 파일 다시 올리기`}>
      <div className="space-y-1">
        <Label htmlFor={`${id}-file`}>보고서 한글 파일 (HWPX)</Label>
        <input
          id={`${id}-file`}
          type="file"
          accept=".hwpx"
          className={FILE_INPUT}
          disabled={up.pending}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            setAsking(false);
            up.clear();
          }}
        />
      </div>
      {asking && (
        <div role="alertdialog" aria-label="덮어쓰기 확인" className="space-y-2 rounded-lg border border-destructive/40 p-2.5">
          <p className="text-sm">지금 적힌 내용이 올린 파일의 내용으로 모두 바뀝니다. 파일에서 못 읽은 칸은 비워집니다.</p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="destructive" onClick={go}>
              파일 내용으로 바꾸기
            </Button>
            <Button type="button" size="sm" variant="outline" onClick={() => setAsking(false)}>
              그대로 두기
            </Button>
          </div>
        </div>
      )}
      {up.local && (
        <p role="alert" className="text-sm text-destructive">
          {up.local}
        </p>
      )}
      {up.pending ? <Waiting onCancel={stop} /> : up.cancelled && <p className="text-xs text-muted-foreground">{CANCELLED}</p>}
      <ProblemBanner error={up.error} />
      {!asking && !up.pending && (
        <div className="flex flex-wrap gap-2">
          <Button type="submit" variant="outline" size="sm">
            <FileUp aria-hidden="true" />
            올리기
          </Button>
          <Button type="button" variant="ghost" size="sm" onClick={onDone}>
            닫기
          </Button>
        </div>
      )}
    </form>
  );
}

function PhaseRow({ docId, projectId, fresh }: { docId: string; projectId: string; fresh: boolean }) {
  const q = useReport(docId);
  const stored = useReportStored(projectId);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const gid = React.useId();
  const [editing, setEditing] = React.useState(fresh);
  const [uploading, setUploading] = React.useState(false);
  const [again, setAgain] = React.useState(false);
  const doc = q.data?.doc;
  const result = useUploadResult(doc).data?.upload ?? null;
  const current = doc?.content?.report_phase;
  React.useEffect(() => {
    if (fresh) setEditing(true);
  }, [fresh]);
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
      {doc && result && <UploadResult key={`${doc.version}-${again}`} view={result} open={fresh || again} />}
      {doc &&
        (editing ? (
          <ContentEditor doc={doc} projectId={projectId} marks={uploadMarks(result)} checks={uploadChecks(result)} onDone={() => setEditing(false)} />
        ) : uploading ? (
          <Reupload
            doc={doc}
            projectId={projectId}
            onDone={() => {
              setUploading(false);
              setAgain(true);
            }}
          />
        ) : (
          <div className="flex flex-wrap gap-1">
            <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(true)} aria-label={`${doc.title || "보고서"} 내용 넣기·고치기`}>
              <Pencil aria-hidden="true" />
              내용 넣기·고치기
            </Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => setUploading(true)} aria-label={`${doc.title || "보고서"} 한글 파일 다시 올리기`}>
              <FileUp aria-hidden="true" />
              한글 파일 다시 올리기
            </Button>
          </div>
        ))}
      <ProblemBanner error={q.error ?? error} />
    </li>
  );
}

/** 보고서 칸별 글 — 서식(별지 제6호) 항목 목록 그대로. 치는 동안 저장하지 않고 [저장]에서 한 번 */
function ContentEditor({
  doc,
  projectId,
  marks,
  checks,
  onDone,
}: {
  doc: ReportDoc;
  projectId: string;
  marks: Record<string, string>;
  checks: Record<string, string>;
  onDone: () => void;
}) {
  const form = useReportForm(true);
  const stored = useReportStored(projectId);
  const qc = useQueryClient();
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
      // 고쳐 저장한 칸은 '확인할 칸'에서 빠진다 — 읽은 결과를 다시 묻는다
      void qc.invalidateQueries({ queryKey: reportKeys.upload(doc.id) });
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };
  const first = textsFrom(sections, (doc.content?.values ?? {}) as Record<string, unknown>);
  if (form.isPending) return <SkeletonBlock lines={3} />;
  return (
    <div role="group" aria-label={`${doc.title || "보고서"} 내용`} className="space-y-3 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">보고서 한글 파일의 칸별 글을 옮겨 붙입니다. 문단 칸은 한 줄에 한 문단입니다.</p>
      {sections.map((s) => {
        // 못 읽은 칸은 비어 있는 동안만, 확인할 칸(값은 들어갔다)은 값이 있어도 알린다
        const missed = marks[s.key] !== undefined && !(shown[s.key] ?? "").trim() ? marks[s.key] || "올린 파일에서 읽지 못한 칸입니다" : null;
        // 확인할 칸은 사용자가 그 칸을 고치기 시작하면 알림을 숨긴다(이미 보고 고치는 중이다)
        const touched = (shown[s.key] ?? "") !== (first[s.key] ?? "");
        const note = missed ?? (checks[s.key] !== undefined && !touched ? checks[s.key] || "글이 섞였을 수 있습니다 — 확인해 주십시오" : null);
        const described = note ? { "aria-describedby": `${id}-${s.key}-note` } : {};
        return (
          <div key={s.key} className="space-y-1">
            <Label htmlFor={`${id}-${s.key}`}>{s.title}</Label>
            {s.kind === "paragraphs" ? (
              <Textarea id={`${id}-${s.key}`} rows={3} value={shown[s.key] ?? ""} onChange={(e) => setTexts({ ...shown, [s.key]: e.target.value })} {...described} />
            ) : (
              <Input id={`${id}-${s.key}`} value={shown[s.key] ?? ""} onChange={(e) => setTexts({ ...shown, [s.key]: e.target.value })} {...described} />
            )}
            {note && (
              <p id={`${id}-${s.key}-note`} className="text-xs text-muted-foreground">
                올린 파일: {note}
              </p>
            )}
          </div>
        );
      })}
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

function PhaseChoice({ name, phase, onPick, disabled }: { name: string; phase: ReportPhase | null; onPick: (p: ReportPhase) => void; disabled: boolean }) {
  return (
    <fieldset>
      <legend className="text-sm font-medium">보고서 종류 (필수)</legend>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
        {PHASES.map((p) => (
          <label key={p.key} className="flex items-center gap-2 text-sm">
            <input type="radio" name={name} className="size-4 accent-primary" checked={phase === p.key} onChange={() => onPick(p.key)} disabled={disabled} />
            {p.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

const PHASE_NEEDED = "중간 보고서인지 완료 보고서인지 고르십시오.";

/** 한글 파일 올리기 — 종류 고르기 → 파일 고르기 → 올림. 읽은 결과는 새로 붙은 보고서 줄에 보인다 */
function Upload({ projectId, onUploaded }: { projectId: string; onUploaded: (docId: string) => void }) {
  const stored = useUploadStored(projectId);
  const [phase, setPhase] = React.useState<ReportPhase | null>(null);
  const [file, setFile] = React.useState<File | null>(null);
  const [touched, setTouched] = React.useState(false);
  const [turn, setTurn] = React.useState(0);
  const id = React.useId();
  const up = useUpload<{ file: File; phase: ReportPhase }>(async (args, signal) => {
    const out = await uploadReport(projectId, args.phase, args.file, signal);
    stored(out);
    setPhase(null);
    setFile(null);
    setTouched(false);
    setTurn((n) => n + 1); // 파일 칸을 비운다
    onUploaded(out.doc.id);
  });
  const refresh = useRefreshAfterCancel(projectId);
  const stop = () => {
    up.cancel();
    refresh(); // 취소해도 서버가 이미 받았을 수 있다 — 목록을 다시 불러 실제 상태를 보인다
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!phase || up.pending) return;
    void up.start(file, { file: file as File, phase });
  };
  return (
    <form onSubmit={submit} className="space-y-2 border-t pt-3" aria-label="한글 파일 올리기">
      <div>
        <h3 className="text-sm font-semibold">한글 파일로 올리기</h3>
        <p className="mt-0.5 text-xs text-muted-foreground">
          연구완료(중간) 보고서 한글 파일(HWPX)을 올리면 칸을 읽어 채웁니다. 읽지 못한 칸과 5,000자를 넘는 칸은 비워 두고 알려 드립니다. 올린 원본 파일은 그대로 보관합니다.
        </p>
      </div>
      <PhaseChoice name={`${id}-up`} phase={phase} onPick={setPhase} disabled={up.pending} />
      <div className="space-y-1">
        <Label htmlFor={`${id}-file`}>보고서 한글 파일 (HWPX)</Label>
        <input
          key={turn}
          id={`${id}-file`}
          type="file"
          accept=".hwpx"
          className={FILE_INPUT}
          disabled={up.pending}
          onChange={(e) => {
            setFile(e.target.files?.[0] ?? null);
            up.clear();
          }}
        />
      </div>
      {touched && !phase && (
        <p role="alert" className="text-sm text-destructive">
          {PHASE_NEEDED}
        </p>
      )}
      {up.local && phase && (
        <p role="alert" className="text-sm text-destructive">
          {up.local}
        </p>
      )}
      {up.pending ? <Waiting onCancel={stop} /> : up.cancelled && <p className="text-xs text-muted-foreground">{CANCELLED}</p>}
      <ProblemBanner error={up.error} />
      {!up.pending && (
        <Button type="submit" variant="outline" size="sm">
          <FileUp aria-hidden="true" />
          한글 파일 올리기
        </Button>
      )}
    </form>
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
  const problem = phase ? null : PHASE_NEEDED;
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
      <div>
        <h3 className="text-sm font-semibold">빈 보고서 붙이기</h3>
        <p className="mt-0.5 text-xs text-muted-foreground">파일 없이 붙인 뒤 [내용 넣기·고치기]에서 칸별 글을 옮겨 붙입니다.</p>
      </div>
      <PhaseChoice name={`${id}-new`} phase={phase} onPick={setPhase} disabled={busy} />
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

/** 잠긴 보고서(ADR 0108) — 제목과 "잠김" 안내만. 고르기·다시 올리기·내용 고치기는 없다(서버가 막는다).
 *  지우기는 위 문서 목록의 잠긴 줄에서 한다. */
function LockedReportRow({ doc }: { doc: DocRef }) {
  return (
    <li data-locked="true" className="space-y-1 rounded-lg border border-dashed bg-muted/40 p-3">
      <p className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 break-words text-sm font-medium">{doc.title?.trim() || "제목 없는 보고서"}</span>
        <span className="inline-flex items-center gap-1 rounded-md bg-apricot px-2 py-0.5 text-xs font-semibold text-apricot-foreground">
          <Lock className="size-3.5" aria-hidden="true" />
          잠김
        </span>
      </p>
      <p className="break-words text-xs text-muted-foreground">{doc.lock_message?.trim() || LOCKED_NOTE}</p>
    </li>
  );
}

export default function ReportPanel({ project }: { project: ProjectRef }) {
  const reports = (project.documents ?? []).filter((d) => d.kind === "report");
  const [fresh, setFresh] = React.useState<string | null>(null);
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
          {reports.map((d) =>
            isLockedDoc(d) ? (
              <LockedReportRow key={d.doc_id} doc={d} />
            ) : (
              <PhaseRow key={d.doc_id} docId={d.doc_id} projectId={project.id} fresh={fresh === d.doc_id} />
            ),
          )}
        </ul>
      )}
      <Upload projectId={project.id} onUploaded={setFresh} />
      <Attach projectId={project.id} />
    </section>
  );
}
