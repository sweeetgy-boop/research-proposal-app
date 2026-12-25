/** 보고서 [내용 넣기·고치기] — 서식(별지 제6호) 항목을 서식 순서대로: 글 칸·선택 칸·표 (ADR 0114).
 *  선택지·열·행 이름은 서식 등록의 것만 그린다. 치는 동안 저장하지 않고 [저장]에서 한 번(`base_version`).
 *  **내가 고친 칸만** 보낸다 — 편집을 연 때의 값을 바탕으로 두고, 저장할 때 그 문서의 가장 새 값 위에 고친 칸만 얹는다.
 *  손대지 않은 칸은 서식과 맞든 안 맞든 저장된 값 그대로다(화면이 못 읽은 값을 조용히 비우지 않는다).
 *  버전 충돌(409) 뒤에는 최신 내용을 다시 읽어 내 고침만 얹어 저장할 수 있다. 저장이 거절되면 어느 칸 때문인지 짚어 준다.
 *  올린 파일의 "못 읽은 칸"·"확인할 칸" 안내는 글·선택·표 어느 칸에나 붙고, 그 칸에 손대면 사라진다.
 *  분야 칸이 비어 있으면 과제에서 확인한 분야가 골라진 것으로 보이고 저장하면 들어간다(ADR 0124 — `planned.withField`). 네 성과 칸에는
 *  계획했던 성과가 참고 한 줄로 붙는다(값이 아니다).
 *  표는 줄마다 카드(칸 이름 + 입력)로 그린다 — 좁은 화면에서도 가로로 밀지 않는다. 문서의 글은 글자로만 그린다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { isApiError } from "@/api/client";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { lockedDetail } from "@/lib/lockedDoc";
import { getReport, reportKeys, saveValues, useReportForm, useReportStored, type ReportDoc, type ReportSection } from "./api";
import {
  cellRows,
  changedKeys,
  grouped,
  isEmpty,
  isLongCell,
  load,
  MAX_CELL_CHARS,
  problemsOf,
  rowLimit,
  shownRows,
  tidy,
  touched,
  valuesFrom,
  type EditorState,
  type TableRow,
} from "./model";
import { BLANK_FIELD_HOW, FIELD_KEY, fieldToShow, withField, type ConfirmedField, type PlannedGroup } from "./planned";
import { PlannedHint } from "./PlannedOutcomes";

const MISFIT_NOTE = "저장된 값이 서식과 맞지 않아 비워 보입니다. 손대지 않으면 저장된 값을 그대로 둡니다 — 이 칸을 고치면 지금 보이는 대로 바뀝니다.";
const CLEARED_NOTE = "저장하면 이 칸은 비워집니다.";
const MISSED_NOTE = "올린 파일에서 읽지 못한 칸입니다";
const CHECK_NOTE: Record<string, string> = {
  choice: "읽은 표시가 맞는지 확인해 주십시오",
  table: "읽은 표가 맞는지 확인해 주십시오",
};
const CHECK_TEXT_NOTE = "글이 섞였을 수 있습니다 — 확인해 주십시오";
const LONG_CELL_NOTE = "5,000자를 넘습니다 — 이 표를 고치려면 줄여야 저장됩니다";
const NONE = "고르지 않음";
type Values = Record<string, unknown>;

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
  hint,
}: {
  section: ReportSection;
  id: string;
  rows: TableRow[];
  onChange: (next: TableRow[]) => void;
  describedBy?: string;
  /** 표 제목 아래의 참고 한 줄 */
  hint?: React.ReactNode;
}) {
  const columns = section.columns ?? [];
  const fixed = (section.rows?.length ?? 0) > 0;
  const shown = shownRows(section, rows);
  const limit = rowLimit(section);
  const full = shown.length >= limit;
  const addRef = React.useRef<HTMLButtonElement>(null);
  const cellId = (i: number, key: string) => `${id}-${i}-${key}`;
  // 줄을 지운 뒤의 포커스 — 지운 자리에 올라온 줄의 첫 칸(마지막 줄을 지웠으면 그 앞 줄, 남은 줄이 없으면 [줄 더하기]).
  // 지우기 단추에 남겨 두면 연달아 누를 때 다음 줄이 지워지고, 표 끝의 단추로 보내면 화면이 표 끝으로 튄다
  const [after, setAfter] = React.useState<{ row: number; turn: number } | null>(null);
  React.useEffect(() => {
    if (!after) return;
    const first = columns[0];
    const cell = after.row >= 0 && first ? document.getElementById(cellId(after.row, first.key)) : null;
    (cell ?? addRef.current)?.focus();
  }, [after]);
  const setCell = (i: number, key: string, text: string) => onChange(shown.map((r, n) => (n === i ? { ...r, [key]: text } : r)));
  const remove = (i: number) => {
    onChange(shown.filter((_, n) => n !== i));
    setAfter((prev) => ({ row: Math.min(i, shown.length - 2), turn: (prev?.turn ?? 0) + 1 }));
  };
  return (
    <fieldset className="space-y-2" aria-describedby={describedBy} data-testid={`report-table-${section.key}`}>
      <legend className="text-sm font-medium">{section.title}</legend>
      {hint}
      {shown.length === 0 && <p className="text-xs text-muted-foreground">적힌 줄이 없습니다.</p>}
      {shown.map((row, i) => {
        const rowName = fixed ? (section.rows?.[i]?.title ?? `${i + 1}번째 줄`) : `${i + 1}번째 줄`;
        return (
          <div key={i} role="group" aria-label={`${section.title} ${rowName}`} data-row className="grid grid-cols-1 gap-2 rounded-lg border p-2 sm:grid-cols-2 lg:grid-cols-4">
            <p className="col-span-full text-xs font-medium text-muted-foreground">{rowName}</p>
            {columns.map((c) => {
              const here = cellId(i, c.key);
              const long = isLongCell(row[c.key] ?? "");
              return (
                <div key={c.key} className="min-w-0 space-y-1">
                  <Label htmlFor={here} className="text-xs">
                    {c.title}
                  </Label>
                  <Textarea
                    id={here}
                    rows={cellRows(row[c.key] ?? "")}
                    className="min-h-10"
                    maxLength={MAX_CELL_CHARS}
                    value={row[c.key] ?? ""}
                    onChange={(e) => setCell(i, c.key, e.target.value)}
                    aria-invalid={long || undefined}
                    aria-describedby={long ? `${here}-long` : undefined}
                  />
                  {long && (
                    <p id={`${here}-long`} className="text-xs text-destructive">
                      {LONG_CELL_NOTE}
                    </p>
                  )}
                </div>
              );
            })}
            {!fixed && (
              <div className="flex items-end">
                <Button type="button" variant="ghost" size="sm" aria-label={`${section.title} ${rowName} 지우기`} onClick={() => remove(i)}>
                  <Trash2 aria-hidden="true" />
                  줄 지우기
                </Button>
              </div>
            )}
          </div>
        );
      })}
      {!fixed && (
        <Button ref={addRef} type="button" variant="outline" size="sm" disabled={full} aria-label={`${section.title} 줄 더하기`} onClick={() => onChange([...shown, {}])}>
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
  confirmed,
  planned,
  onDone,
}: {
  doc: ReportDoc;
  projectId: string;
  /** 올린 파일에서 못 읽었거나 길어서 비운 칸의 까닭 */
  marks: Record<string, string>;
  /** 값은 들어갔지만 확인할 칸의 까닭 */
  checks: Record<string, string>;
  /** 과제에서 사용자가 확인한 분야 — 분야 칸이 비어 있을 때만 쓴다 */
  confirmed: ConfirmedField | null;
  /** 계획했던 성과 — 그 칸 제목 아래의 참고 한 줄 */
  planned: PlannedGroup[];
  onDone: () => void;
}) {
  const form = useReportForm(true);
  const stored = useReportStored(projectId);
  const qc = useQueryClient();
  const sections = React.useMemo(() => form.data ?? [], [form.data]);
  // 편집을 연 때의 값 — "내가 고친 칸"은 이것과 견준다. 문서가 뒤에서 새로 읽혀도 바뀌지 않는다
  const [base] = React.useState<Values>(() => (doc.content?.values ?? {}) as Values);
  const loaded = React.useMemo(() => load(sections, base), [sections, base]);
  const [edited, setEdited] = React.useState<EditorState | null>(null);
  const [cleared, setCleared] = React.useState<Record<string, true>>({});
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const id = React.useId();
  const shown = edited ?? loaded.state;
  // 분야를 사용자가 직접 고르면(고르지 않음 포함) 확인값을 더 얹지 않는다
  const [fieldPicked, setFieldPicked] = React.useState(false);
  const emptyField = fieldToShow(sections, base, confirmed);
  const preset = fieldPicked ? null : emptyField;
  const setText = (key: string, text: string) => setEdited({ ...shown, texts: { ...shown.texts, [key]: text } });
  const setChoice = (key: string, picked: string[]) => {
    if (key === FIELD_KEY) setFieldPicked(true);
    setEdited({ ...shown, choices: { ...shown.choices, [key]: picked } });
  };
  const setTable = (key: string, rows: TableRow[]) => setEdited({ ...shown, tables: { ...shown.tables, [key]: rows } });
  const setClear = (key: string, on: boolean) =>
    setCleared((prev) => {
      const next = { ...prev };
      if (on) next[key] = true;
      else delete next[key];
      return next;
    });
  /** `onto` 문서(가장 새 내용)의 값 위에 내가 고친 칸만 얹어 그 버전으로 저장한다. 보내기 전에 화면의 표를 보내는 꼴로
   *  접는다(빈 줄을 뺀다) — 거절되면 서버가 알리는 줄 번호와 화면의 줄 번호가 같은 줄을 가리킨다 */
  const send = async (onto: () => Promise<ReportDoc> | ReportDoc) => {
    const now = tidy(sections, shown);
    setEdited(now);
    setSaving(true);
    setError(null);
    try {
      const target = await onto();
      const mineOnto = valuesFrom(sections, now, loaded, (target.content?.values ?? {}) as Values, cleared);
      const out = await saveValues(target, preset ? withField(sections, mineOnto, confirmed) : mineOnto);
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
  const save = () => void send(() => doc);
  /** 버전 충돌 뒤 — 최신 문서를 다시 읽어 그 위에 내 고침만 얹는다 */
  const saveOnLatest = () => void send(async () => (await getReport(doc.id)).doc);
  const conflict = isApiError(error) && error.status === 409 && !lockedDetail(error);
  const mine = changedKeys(sections, shown, loaded, cleared);
  const mineTitles = sections.filter((s) => mine.includes(s.key)).map((s) => `'${s.title}'`);
  // [저장]이 함께 넣을 분야 — 고친 칸에는 들지 않으므로 따로 알린다
  const withIt = preset && confirmed ? `분야(${confirmed.label})` : "";
  const onTop = [mine.length > 0 || !withIt ? `내가 고친 칸 ${mine.length}개` : "", withIt].filter(Boolean).join("와 ");
  // 저장이 거절되면(충돌·잠김이 아닌 경우) 어느 칸 때문인지 짚는다 — 고치는 대로 목록에서 빠진다
  const refused = !!error && !conflict && !lockedDetail(error);
  const problems = refused ? problemsOf(sections, shown, loaded, cleared, !!doc.form_id) : [];
  /** 칸 아래 안내 한 줄 — 서식과 맞지 않던 값 > 못 읽은 칸(비어 있는 동안) > 확인할 칸(손대기 전까지) */
  const noteOf = (s: ReportSection): string | null => {
    const changed = touched(s, shown, loaded.state);
    if (loaded.misfit[s.key]) return changed ? null : cleared[s.key] ? CLEARED_NOTE : MISFIT_NOTE;
    if (marks[s.key] !== undefined && isEmpty(s, shown)) return `올린 파일: ${marks[s.key] || MISSED_NOTE}`;
    if (checks[s.key] !== undefined && !changed) return `올린 파일: ${checks[s.key] || CHECK_NOTE[s.kind] || CHECK_TEXT_NOTE}`;
    return null;
  };
  /** 분야 칸의 확인값 안내 — 올린 파일의 까닭을 가리지 않게 따로 만든다 */
  const fieldNote = (s: ReportSection): string | null => {
    if (s.key !== FIELD_KEY || !emptyField || !confirmed) return null;
    if (preset) return `과제에서 확인한 분야(${confirmed.label})를 골라 두었습니다. [저장]하면 들어갑니다. 여기서 바꿔도 과제의 분야는 바뀌지 않습니다.`;
    return isEmpty(s, shown) && doc.form_id ? `비워 두면 한글 파일의 분야 칸은 과제에서 확인한 분야(${confirmed.label})로 채워 나갑니다. ${BLANK_FIELD_HOW}` : null;
  };
  if (form.isPending) return <SkeletonBlock lines={3} />;
  return (
    <div role="group" aria-label={`${doc.title || "보고서"} 내용`} className="space-y-4 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">
        보고서 한글 파일의 칸별 내용을 넣거나 고칩니다. 문단 칸은 한 줄에 한 문단입니다. 선택 칸과 표도 여기서 고칩니다. [저장]을 눌러야 바뀌고, 고친 칸{preset ? "과 골라 둔 분야 칸" : ""}만 바뀝니다.
      </p>
      {grouped(sections).map((g, n) => (
        <div key={`${n}-${g.name}`} className="space-y-3">
          {g.name && <h3 className="border-b pb-1 text-sm font-semibold">{g.name}</h3>}
          {g.items.map((s) => {
            const note = [fieldNote(s), noteOf(s)].filter(Boolean).join(" ");
            const noteId = `${id}-${s.key}-note`;
            const items = planned.find((p) => p.key === s.key)?.items;
            const hintId = `${id}-${s.key}-plan`;
            const described = [items?.length ? hintId : "", note ? noteId : ""].filter(Boolean).join(" ") || undefined;
            const hint = <PlannedHint id={hintId} items={items} />;
            const flagged = problems.some((p) => p.key === s.key);
            // 서식과 맞지 않아 비워 보이는 칸 — 고치지 않고 비우려면 따로 고른다(손대지 않은 칸은 그대로 두기 때문)
            const canClear = !!loaded.misfit[s.key] && !touched(s, shown, loaded.state);
            return (
              <div key={s.key} className="space-y-1" data-problem={flagged || undefined}>
                {s.kind === "choice" ? (
                  <ChoiceField section={s} name={`${id}-${s.key}`} picked={s.key === FIELD_KEY && preset ? [preset] : (shown.choices[s.key] ?? [])} onChange={(p) => setChoice(s.key, p)} describedBy={described} />
                ) : s.kind === "table" ? (
                  <TableField section={s} id={`${id}-${s.key}`} rows={shown.tables[s.key] ?? []} onChange={(r) => setTable(s.key, r)} describedBy={described} hint={hint} />
                ) : (
                  <>
                    <Label htmlFor={`${id}-${s.key}`}>{s.title}</Label>
                    {hint}
                    {s.kind === "paragraphs" ? (
                      <Textarea id={`${id}-${s.key}`} rows={3} value={shown.texts[s.key] ?? ""} onChange={(e) => setText(s.key, e.target.value)} aria-describedby={described} />
                    ) : (
                      <Input id={`${id}-${s.key}`} value={shown.texts[s.key] ?? ""} onChange={(e) => setText(s.key, e.target.value)} aria-describedby={described} />
                    )}
                  </>
                )}
                {note && (
                  <p id={noteId} className={flagged ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>
                    {note}
                  </p>
                )}
                {canClear && (
                  <Button type="button" variant="outline" size="sm" aria-label={`${s.title} ${cleared[s.key] ? "그대로 두기" : "이 칸 비우기"}`} onClick={() => setClear(s.key, !cleared[s.key])}>
                    {cleared[s.key] ? "그대로 두기" : "이 칸 비우기"}
                  </Button>
                )}
              </div>
            );
          })}
        </div>
      ))}
      <ProblemBanner error={form.error ?? error} />
      {problems.length > 0 && (
        <div role="alert" data-testid="report-edit-problems" className="space-y-1 rounded-lg border border-destructive/40 p-2.5">
          <p className="text-sm font-medium">확인할 칸</p>
          <ul className="list-disc space-y-0.5 pl-5 text-xs">
            {problems.map((p) => (
              <li key={p.key} className="break-words">
                '{p.title}' — {p.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {conflict && (
        <div role="group" aria-label="저장 충돌" className="space-y-2 rounded-lg border border-destructive/40 p-2.5">
          <p className="text-sm">다른 창에서 먼저 저장해 문서가 바뀌었습니다. {onTop}만 최신 내용 위에 얹어 다시 저장할 수 있습니다.</p>
          {mineTitles.length > 0 && (
            <p className="break-words text-xs" data-testid="report-edit-mine">
              내가 고친 칸: {mineTitles.slice(0, 5).join(" · ")}
              {mineTitles.length > 5 ? ` 외 ${mineTitles.length - 5}개` : ""}
            </p>
          )}
          <Button type="button" size="sm" onClick={saveOnLatest} disabled={saving}>
            최신 내용에 내 고침을 얹어 다시 저장
          </Button>
          {preset && <p className="text-xs text-muted-foreground">최신 내용에 분야가 이미 골라져 있으면 그것을 그대로 둡니다.</p>}
          <p className="text-xs text-muted-foreground">
            다른 창에서 같은 칸을 고쳤다면 내 값으로 바뀝니다(표는 표 전체가 한 칸입니다). 내가 손대지 않은 칸은 최신 내용 그대로 둡니다.
          </p>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" onClick={save} disabled={saving || sections.length === 0} aria-describedby={withIt ? `${id}-with-field` : undefined}>
          {saving ? "저장하는 중…" : "저장"}
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone}>
          취소
        </Button>
        {withIt && (
          <p id={`${id}-with-field`} className="text-xs text-muted-foreground" data-testid="report-saves-field">
            {withIt}도 함께 저장됩니다.
          </p>
        )}
      </div>
    </div>
  );
}
