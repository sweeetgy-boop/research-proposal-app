/** 고치는 칸들 — 문장(글과 출처), 큰 숫자, 도해. 값을 받아 바뀐 값을 돌려줄 뿐 저장하지 않는다. */
import * as React from "react";
import { Plus, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import type { BigFigure, Diagram, Measure, Sentence } from "./api";
import { ARROWS, DIAGRAMS, emptyMeasure, newSentence, SHAPES, TONES, withText } from "./model";
import { Picked } from "./picked";

type Set<T> = (value: T) => void;

export function Text({ label, value, onChange, rows }: { label: string; value: string; onChange: Set<string>; rows?: number }) {
  const id = React.useId();
  const { off } = React.useContext(Picked);
  return (
    <div className="space-y-1">
      <Label htmlFor={id}>{label}</Label>
      {rows ? <Textarea id={id} rows={rows} value={value} disabled={off} onChange={(e) => onChange(e.target.value)} /> : <Input id={id} value={value} disabled={off} onChange={(e) => onChange(e.target.value)} />}
    </div>
  );
}

export function Sources({ label, value, onChange }: { label: string; value: string[]; onChange: Set<string[]> }) {
  const { items, off } = React.useContext(Picked);
  const by = new Map(items.map((i) => [i.id, i]));
  const rest = items.filter((i) => !value.includes(i.id));
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      <span className="font-medium text-muted-foreground">출처</span>
      {value.length === 0 && <span className="font-semibold text-destructive">없음</span>}
      {value.map((id) => {
        const title = by.get(id)?.title ?? "고르지 않은 소식";
        return (
          <span key={id} className="inline-flex max-w-60 items-center gap-1 rounded-md bg-muted py-0.5 pl-2">
            <span className="truncate" title={title}>
              {title}
            </span>
            <button type="button" disabled={off} className="inline-flex size-6 items-center justify-center rounded hover:bg-accent" aria-label={`${label} 출처 빼기 — ${title}`} onClick={() => onChange(value.filter((x) => x !== id))}>
              <X className="size-3.5" aria-hidden="true" />
            </button>
          </span>
        );
      })}
      {rest.length > 0 && (
        <Select className="h-8 w-32 px-2 py-0 text-xs" aria-label={`${label} 출처 더하기`} value="" disabled={off} onChange={(e) => e.target.value && onChange([...value, e.target.value])}>
          <option value="">출처 더하기</option>
          {rest.map((i) => (
            <option key={i.id} value={i.id}>
              {i.title}
            </option>
          ))}
        </Select>
      )}
    </div>
  );
}

export function One({ label, value, onChange, rows = 2 }: { label: string; value: Sentence; onChange: Set<Sentence>; rows?: number }) {
  return (
    <div className="space-y-1.5">
      <Text label={label} rows={rows} value={value.text} onChange={(text) => onChange(withText(value, text))} />
      <Sources label={label} value={value.sources} onChange={(sources) => onChange({ ...value, sources })} />
    </div>
  );
}

/** 여러 개를 더하고 빼는 줄 */
export function Rows<T>({ label, value, onChange, make, max, children }: { label: string; value: T[]; onChange: Set<T[]>; make?: () => T; max?: number; children: (row: T, set: Set<T>, name: string) => React.ReactNode }) {
  const { off } = React.useContext(Picked);
  return (
    <div className="space-y-3">
      {value.map((row, i) => {
        const name = value.length > 1 ? `${label} ${i + 1}` : label;
        return (
          <div key={i} className="flex items-start gap-1">
            <div className="min-w-0 flex-1 space-y-2">{children(row, (next) => onChange(value.map((x, n) => (n === i ? next : x))), name)}</div>
            {make && (
              <Button size="icon" variant="ghost" className="mt-5 shrink-0" disabled={off} aria-label={`${name} 빼기`} onClick={() => onChange(value.filter((_, n) => n !== i))}>
                <Trash2 aria-hidden="true" />
              </Button>
            )}
          </div>
        );
      })}
      {make && (!max || value.length < max) && (
        <Button size="sm" variant="ghost" disabled={off} onClick={() => onChange([...value, make()])}>
          <Plus aria-hidden="true" />
          {label} 더하기
        </Button>
      )}
    </div>
  );
}

export function Sentences({ label, value, onChange }: { label: string; value: Sentence[]; onChange: Set<Sentence[]> }) {
  return (
    <Rows label={label} value={value} onChange={onChange} make={() => newSentence(value.at(-1)?.sources ?? [])}>
      {(s, set, name) => <One label={name} value={s} onChange={set} />}
    </Rows>
  );
}

function Value({ label, value, onChange }: { label: string; value: Measure; onChange: Set<Measure> }) {
  return (
    <div className="grid grid-cols-2 gap-2">
      <Text label={`${label} 수`} value={value.value} onChange={(v) => onChange({ ...value, value: v })} />
      <Text label={`${label} 단위`} value={value.unit} onChange={(unit) => onChange({ ...value, unit })} />
    </div>
  );
}

export function Figure({ value, onChange }: { value: BigFigure; onChange: Set<BigFigure> }) {
  return (
    <div className="space-y-1.5">
      <Value label="큰 숫자" value={value.measure} onChange={(measure) => onChange({ ...value, measure })} />
      <Text label="숫자가 없을 때 쓸 낱말" value={value.word} onChange={(word) => onChange({ ...value, word })} />
      <Sources label="큰 숫자" value={value.item ? [value.item] : []} onChange={(ids) => onChange({ ...value, item: ids.at(-1) ?? "" })} />
    </div>
  );
}

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: Record<T, string>; onChange: Set<T> }) {
  const id = React.useId();
  const { off } = React.useContext(Picked);
  return (
    <div className="space-y-1">
      <Label htmlFor={id}>{label}</Label>
      <Select id={id} value={value} disabled={off} onChange={(e) => onChange(e.target.value as T)}>
        {(Object.entries(options) as [T, string][]).map(([k, name]) => (
          <option key={k} value={k}>
            {name}
          </option>
        ))}
      </Select>
    </div>
  );
}

const side = () => ({ label: "", about: "", measure: emptyMeasure(), lines: [] as string[] });
const shapes: Record<Diagram["kind"], () => object> = {
  before_after: () => ({ before: side(), after: side() }),
  flow: () => ({ steps: [flowStep(), flowStep(), flowStep()] }),
  principle: () => ({ rows: [principleRow(), principleRow()] }),
  bars: () => ({ bars: [bar(), bar()] }),
};
const flowStep = () => ({ label: "", note: "", measure: emptyMeasure() });
const principleRow = () => ({ name: "", note: "", state: "", arrows: "none" as const, shape: "straight" as const, tone: "neutral" as const });
const bar = () => ({ label: "", note: "", about: "", measure: emptyMeasure(), strong: false });
const blank = (kind: Diagram["kind"], old?: Diagram | null): Diagram =>
  ({ kind, title: old?.title ?? "", caption: old?.caption ?? "", condition: old?.condition ?? "", sources: old?.sources ?? [], ...shapes[kind]() }) as Diagram;

function Shape({ value: d, onChange }: { value: Diagram; onChange: Set<Diagram> }) {
  const { off } = React.useContext(Picked);
  switch (d.kind) {
    case "before_after":
      return (
        <div className="grid gap-3 sm:grid-cols-2">
          {(["before", "after"] as const).map((k) => {
            const name = k === "before" ? "왼쪽" : "오른쪽";
            const set = (next: object) => onChange({ ...d, [k]: { ...d[k], ...next } });
            return (
              <fieldset key={k} className="space-y-2 rounded-md border p-3">
                <legend className="px-1 text-sm font-semibold">{name}</legend>
                <Text label={`${name} 이름`} value={d[k].label} onChange={(label) => set({ label })} />
                <Text label={`${name} 앞말(“약”)`} value={d[k].about ?? ""} onChange={(about) => set({ about })} />
                <Value label={name} value={d[k].measure} onChange={(measure) => set({ measure })} />
                <Rows label={`${name} 설명`} value={d[k].lines} onChange={(lines) => set({ lines })} make={() => ""} max={10}>
                  {(line, put, label) => <Text label={label} value={line} onChange={put} />}
                </Rows>
              </fieldset>
            );
          })}
        </div>
      );
    case "flow":
      return (
        <Rows label="단계" value={d.steps} onChange={(steps) => onChange({ ...d, steps })} make={flowStep} max={10}>
          {(s, set, name) => (
            <>
              <Text label={`${name} 이름`} value={s.label} onChange={(label) => set({ ...s, label })} />
              <Text label={`${name} 설명`} value={s.note} onChange={(note) => set({ ...s, note })} />
              <Value label={name} value={s.measure} onChange={(measure) => set({ ...s, measure })} />
            </>
          )}
        </Rows>
      );
    case "bars":
      return (
        <Rows label="막대" value={d.bars} onChange={(bars) => onChange({ ...d, bars })} make={bar} max={20}>
          {(b, set, name) => (
            <>
              <Text label={`${name} 이름`} value={b.label} onChange={(label) => set({ ...b, label })} />
              <Text label={`${name} 설명`} value={b.note} onChange={(note) => set({ ...b, note })} />
              <Text label={`${name} 앞말(“약”)`} value={b.about ?? ""} onChange={(about) => set({ ...b, about })} />
              <Value label={name} value={b.measure} onChange={(measure) => set({ ...b, measure })} />
              <label className="flex min-h-8 items-center gap-2 text-sm">
                <Checkbox checked={b.strong} disabled={off} onChange={(e) => set({ ...b, strong: e.target.checked })} />
                강조색으로
              </label>
            </>
          )}
        </Rows>
      );
    case "principle":
      return (
        <Rows label="상태" value={d.rows} onChange={(rows) => onChange({ ...d, rows })} make={principleRow} max={10}>
          {(r, set, name) => (
            <>
              <Text label={`${name} 이름`} value={r.name} onChange={(v) => set({ ...r, name: v })} />
              <Text label={`${name} 설명`} value={r.note} onChange={(note) => set({ ...r, note })} />
              <Text label={`${name}에서 일어나는 일`} value={r.state} onChange={(state) => set({ ...r, state })} />
              <div className="grid gap-2 sm:grid-cols-3">
                <Choice label={`${name} 모양`} value={r.shape} options={SHAPES} onChange={(shape) => set({ ...r, shape })} />
                <Choice label={`${name} 화살표`} value={r.arrows} options={ARROWS} onChange={(arrows) => set({ ...r, arrows })} />
                <Choice label={`${name} 색`} value={r.tone} options={TONES} onChange={(tone) => set({ ...r, tone })} />
              </div>
            </>
          )}
        </Rows>
      );
  }
}

export function DiagramFields({ value, onChange }: { value: Diagram | null; onChange: Set<Diagram> }) {
  const { off } = React.useContext(Picked);
  if (!value) {
    return (
      <Button size="sm" variant="outline" disabled={off} onClick={() => onChange(blank("flow"))}>
        <Plus aria-hidden="true" />
        도해 만들기
      </Button>
    );
  }
  const set = (next: Partial<Diagram>) => onChange({ ...value, ...next } as Diagram);
  return (
    <div className="space-y-3">
      <Choice label="도해의 틀 (바꾸면 틀 안의 글은 비워집니다)" value={value.kind} options={DIAGRAMS} onChange={(kind) => onChange(blank(kind, value))} />
      <Text label="도해 제목" value={value.title} onChange={(title) => set({ title })} />
      <Text label="제목 옆 설명" value={value.caption} onChange={(caption) => set({ caption })} />
      <Text label="조건 (예: 최댓값, 시연 결과)" value={value.condition} onChange={(condition) => set({ condition })} />
      <Shape value={value} onChange={onChange} />
      <Sources label="도해" value={value.sources} onChange={(sources) => set({ sources })} />
    </div>
  );
}
