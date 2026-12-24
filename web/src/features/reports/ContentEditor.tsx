/** 보고서 [내용 넣기·고치기] — 서식(별지 제6호) 항목을 서식 순서대로: 글 칸·선택 칸·표 (ADR 0114).
 *  선택지·열·행 이름은 서식 등록의 것만 그린다. 치는 동안 저장하지 않고 [저장]에서 한 번(`base_version`).
 *  올린 파일의 "못 읽은 칸"·"확인할 칸" 안내는 글·선택·표 어느 칸에나 붙고, 그 칸에 손대면 사라진다.
 *  표는 줄마다 카드(칸 이름 + 입력)로 그린다 — 좁은 화면에서도 가로로 밀지 않는다. 문서의 글은 글자로만 그린다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { reportKeys, saveValues, useReportForm, useReportStored, type ReportDoc, type ReportSection } from "./api";
import { cellRows, grouped, isEmpty, load, MAX_CELL_CHARS, rowLimit, shownRows, touched, valuesFrom, type EditorState, type TableRow } from "./model";

const MISFIT_NOTE = "저장된 값이 서식과 맞지 않아 비워 보입니다. 저장하면 이 칸은 지금 보이는 대로 바뀝니다.";
const MISSED_NOTE = "올린 파일에서 읽지 못한 칸입니다";
const CHECK_NOTE: Record<string, string> = {
  choice: "읽은 표시가 맞는지 확인해 주십시오",
  table: "읽은 표가 맞는지 확인해 주십시오",
};
const CHECK_TEXT_NOTE = "글이 섞였을 수 있습니다 — 확인해 주십시오";
const NONE = "고르지 않음";

function ChoiceField({
  section,
  name,
  picked,
  onChange,
  describedBy,
}: {
  section: ReportSection;
  name: string;
  picked: string[];
  onChange: (next: string[]) => void;
  describedBy?: string;
}) {
  const options = section.options ?? [];
  const many = !!section.multiple;
  const toggle = (key: string, on: boolean) => onChange(on ? [...picked.filter((k) => k !== key), key] : picked.filter((k) => k !== key));
  return (
    <fieldset aria-describedby={describedBy} data-testid={`report-choice-${section.key}`}>
      <legend className="text-sm font-medium">
        {section.title}
        {many && <span className="ml-1 text-xs font-normal text-muted-foreground">(해당하는 것 모두)</span>}
      </legend>
      <div className={options.length > 4 ? "mt-1 flex flex-col gap-1.5" : "mt-1 flex flex-wrap gap-x-4 gap-y-1.5"}>
        {options.map((o) => (
          <label key={o.key} className="flex min-w-0 items-start gap-2 text-sm">
            {many ? (
              <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-primary" checked={picked.includes(o.key)} onChange={(e) => toggle(o.key, e.target.checked)} />
            ) : (
              <input type="radio" name={name} className="mt-0.5 size-4 shrink-0 accent-primary" checked={picked[0] === o.key} onChange={() => onChange([o.key])} />
            )}
            <span className="min-w-0 break-words">{o.title}</span>
          </label>
        ))}
        {!many && (
          <label className="flex min-w-0 items-start gap-2 text-sm text-muted-foreground">
            <input type="radio" name={name} className="mt-0.5 size-4 shrink-0 accent-primary" checked={picked.length === 0} onChange={() => onChange([])} />
            {NONE}
          </label>
        )}
      </div>
    </fieldset>
  );
}

function TableField({
  section,
  id,
  rows,
  onChange,
  describedBy,
}: {
  section: ReportSection;
  id: string;
  rows: TableRow[];
  onChange: (next: TableRow[]) => void;
  describedBy?: string;
}) {
  const columns = section.columns ?? [];
  const fixed = (section.rows?.length ?? 0) > 0;
  const shown = shownRows(section, rows);
  const limit = rowLimit(section);
  const full = shown.length >= limit;
  const setCell = (i: number, key: string, text: string) => onChange(shown.map((r, n) => (n === i ? { ...r, [key]: text } : r)));
  return (
    <fieldset className="space-y-2" aria-describedby={describedBy} data-testid={`report-table-${section.key}`}>
      <legend className="text-sm font-medium">{section.title}</legend>
      {shown.length === 0 && <p className="text-xs text-muted-foreground">적힌 줄이 없습니다.</p>}
      {shown.map((row, i) => {
        const rowName = fixed ? (section.rows?.[i]?.title ?? `${i + 1}번째 줄`) : `${i + 1}번째 줄`;
        return (
          <div key={i} role="group" aria-label={`${section.title} ${rowName}`} data-row className="grid grid-cols-1 gap-2 rounded-lg border p-2 sm:grid-cols-2 lg:grid-cols-4">
            <p className="col-span-full text-xs font-medium text-muted-foreground">{rowName}</p>
            {columns.map((c) => (
              <div key={c.key} className="min-w-0 space-y-1">
                <Label htmlFor={`${id}-${i}-${c.key}`} className="text-xs">
                  {c.title}
                </Label>
                <Textarea
                  id={`${id}-${i}-${c.key}`}
                  rows={cellRows(row[c.key] ?? "")}
                  className="min-h-10"
                  maxLength={MAX_CELL_CHARS}
                  value={row[c.key] ?? ""}
                  onChange={(e) => setCell(i, c.key, e.target.value)}
                />
              </div>
            ))}
            {!fixed && (
              <div className="flex items-end">
                <Button type="button" variant="ghost" size="sm" aria-label={`${section.title} ${rowName} 지우기`} onClick={() => onChange(shown.filter((_, n) => n !== i))}>
                  <Trash2 aria-hidden="true" />
                  줄 지우기
                </Button>
              </div>
            )}
          </div>
        );
      })}
      {!fixed && (
        <Button type="button" variant="outline" size="sm" disabled={full} aria-label={`${section.title} 줄 더하기`} onClick={() => onChange([...shown, {}])}>
          <Plus aria-hidden="true" />
          줄 더하기
        </Button>
      )}
      {!fixed && full && <p className="text-xs text-muted-foreground">표 하나는 {limit}줄까지입니다.</p>}
    </fieldset>
  );
}

/** 보고서 칸별 값 — 서식 항목 목록 그대로. 치는 동안 저장하지 않고 [저장]에서 한 번 */
export function ContentEditor({
  doc,
  projectId,
  marks,
  checks,
  onDone,
}: {
  doc: ReportDoc;
  projectId: string;
  /** 올린 파일에서 못 읽었거나 길어서 비운 칸의 까닭 */
  marks: Record<string, string>;
  /** 값은 들어갔지만 확인할 칸의 까닭 */
  checks: Record<string, string>;
  onDone: () => void;
}) {
  const form = useReportForm(true);
  const stored = useReportStored(projectId);
  const qc = useQueryClient();
  const sections = React.useMemo(() => form.data ?? [], [form.data]);
  const old = React.useMemo(() => (doc.content?.values ?? {}) as Record<string, unknown>, [doc.content]);
  const loaded = React.useMemo(() => load(sections, old), [sections, old]);
  const [edited, setEdited] = React.useState<EditorState | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const id = React.useId();
  const shown = edited ?? loaded.state;
  const setText = (key: string, text: string) => setEdited({ ...shown, texts: { ...shown.texts, [key]: text } });
  const setChoice = (key: string, picked: string[]) => setEdited({ ...shown, choices: { ...shown.choices, [key]: picked } });
  const setTable = (key: string, rows: TableRow[]) => setEdited({ ...shown, tables: { ...shown.tables, [key]: rows } });
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const out = await saveValues(doc, valuesFrom(sections, shown, loaded, old));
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
  /** 칸 아래 안내 한 줄 — 서식과 맞지 않던 값 > 못 읽은 칸(비어 있는 동안) > 확인할 칸(손대기 전까지) */
  const noteOf = (s: ReportSection): string | null => {
    const changed = touched(s, shown, loaded.state);
    if (loaded.misfit[s.key]) return changed ? null : MISFIT_NOTE;
    if (marks[s.key] !== undefined && isEmpty(s, shown)) return `올린 파일: ${marks[s.key] || MISSED_NOTE}`;
    if (checks[s.key] !== undefined && !changed) return `올린 파일: ${checks[s.key] || CHECK_NOTE[s.kind] || CHECK_TEXT_NOTE}`;
    return null;
  };
  if (form.isPending) return <SkeletonBlock lines={3} />;
  return (
    <div role="group" aria-label={`${doc.title || "보고서"} 내용`} className="space-y-4 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">
        보고서 한글 파일의 칸별 내용을 넣거나 고칩니다. 문단 칸은 한 줄에 한 문단입니다. 선택 칸과 표도 여기서 고칩니다. [저장]을 눌러야 바뀝니다.
      </p>
      {grouped(sections).map((g, n) => (
        <div key={`${n}-${g.name}`} className="space-y-3">
          {g.name && <h3 className="border-b pb-1 text-sm font-semibold">{g.name}</h3>}
          {g.items.map((s) => {
            const note = noteOf(s);
            const noteId = `${id}-${s.key}-note`;
            const described = note ? noteId : undefined;
            return (
              <div key={s.key} className="space-y-1">
                {s.kind === "choice" ? (
                  <ChoiceField section={s} name={`${id}-${s.key}`} picked={shown.choices[s.key] ?? []} onChange={(p) => setChoice(s.key, p)} describedBy={described} />
                ) : s.kind === "table" ? (
                  <TableField section={s} id={`${id}-${s.key}`} rows={shown.tables[s.key] ?? []} onChange={(r) => setTable(s.key, r)} describedBy={described} />
                ) : (
                  <>
                    <Label htmlFor={`${id}-${s.key}`}>{s.title}</Label>
                    {s.kind === "paragraphs" ? (
                      <Textarea id={`${id}-${s.key}`} rows={3} value={shown.texts[s.key] ?? ""} onChange={(e) => setText(s.key, e.target.value)} aria-describedby={described} />
                    ) : (
                      <Input id={`${id}-${s.key}`} value={shown.texts[s.key] ?? ""} onChange={(e) => setText(s.key, e.target.value)} aria-describedby={described} />
                    )}
                  </>
                )}
                {note && (
                  <p id={noteId} className="text-xs text-muted-foreground">
                    {note}
                  </p>
                )}
              </div>
            );
          })}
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
