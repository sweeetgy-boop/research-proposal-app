/** 고치기 — 칸마다 글을 고치고 옆에서 쪽을 본다. 저장은 [저장]을 누를 때만, 쪽은 저장한 글로 다시 그린다. */
import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Act, BUSY } from "./Act";
import { pagesUrl, problemsOf, useProposal, usePutBack, useRetitle, type Content, type Highlight, type Item, type MakeIssue, type Monthly, type NewsRow, type NoteBlock, type Weekly } from "./api";
import { Clashes, Refused } from "./Unsaved";
import { DiagramFields, Figure, One, Rows, Sentences, Text } from "./Fields";
import type { StepProps } from "./Maker";
import { newNews, newProposalId, newSentence, pickedItems, placeOf, slotId } from "./model";
import { Pages } from "./Pages";
import { Picked } from "./picked";
import { ProblemList } from "./ProblemList";
import { useDraft, type Draft } from "./useDraft";

interface Ctx {
  issue: MakeIssue;
  busy: boolean;
  dirty: boolean;
}
const Here = React.createContext<Ctx | null>(null);

/** 접는 칸 하나 = 종이의 자리 하나. 이름과 문제는 서버의 것 */
function Slot({ slot, name, also = [], children }: { slot: string; name?: string; /** 이 칸에서 함께 고치는 자리 */ also?: string[]; children: React.ReactNode }) {
  const issue = React.useContext(Here)!.issue;
  const problems = issue.problems.filter((p) => p.slot === slot || also.includes(p.slot));
  return (
    <details className="rounded-lg border bg-card">
      <summary id={slotId(slot)} className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 px-3 py-2 font-semibold">
        {also.map((s) => (
          <span key={s} id={slotId(s)} />
        ))}
        {name ?? issue.slots[slot] ?? "새로 더한 칸"}
        {problems.length > 0 && <Badge variant="destructive">고칠 것 {problems.length}</Badge>}
      </summary>
      <div className="space-y-4 border-t p-3">
        {problems.map((p, i) => (
          <UntrustedText key={i} as="p" className="text-sm font-medium text-destructive" text={p.text} />
        ))}
        {children}
      </div>
    </details>
  );
}
function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="font-bold">{title}</h3>
      {children}
    </section>
  );
}

/** AI 제안 — 담당자가 읽고 확인해야 확정된다 */
function Confirm({ slot, checked, after = "글을 고치면 확인이 풀립니다." }: { slot: string; checked: boolean; /** 고친 뒤에 어떻게 되는가 */ after?: string }) {
  const { issue, busy, dirty } = React.useContext(Here)!;
  const put = useProposal(issue.id);
  const id = React.useId();
  return (
    <div className="space-y-1 rounded-md bg-apricot/40 p-3 text-sm">
      <p className="font-semibold">AI가 제안한 글입니다. 사실과 맞는지, 우리 일에 맞는지 읽고 확인해 주십시오.</p>
      <label className="flex min-h-9 items-center gap-2 font-medium">
        <Checkbox checked={checked} disabled={busy || dirty || put.isPending} aria-describedby={dirty ? id : undefined} onChange={(e) => put.mutate({ base_version: issue.version, slot, checked: e.target.checked })} />
        읽고 확인했습니다
      </label>
      <p id={id} className="text-muted-foreground">
        {dirty ? "고친 글을 저장하면 누를 수 있습니다." : after}
      </p>
      <Refused error={put.error} />
    </div>
  );
}

type SetList<T> = (change: (rows: T[]) => T[]) => void;
const swap =
  <T extends { id: string }>(id: string, next: T) =>
  (rows: T[]) =>
    rows.map((r) => (r.id === id ? next : r));

function Highlights({ rows, accent, set, setAccent }: { rows: Highlight[]; accent: string; set: SetList<Highlight>; setAccent: (id: string) => void }) {
  const { busy } = React.useContext(Here)!;
  const strong = rows.some((h) => h.id === accent) ? accent : rows[0]?.id;
  return (
    <Group title="한눈에">
      {rows.map((h) => {
        const put = (next: Partial<Highlight>) => set(swap(h.id, { ...h, ...next }));
        return (
          <Slot key={h.id} slot={`highlights.${h.id}`}>
            <Figure value={h.figure} onChange={(figure) => put({ figure })} />
            <One label="제목" value={h.title} onChange={(title) => put({ title })} />
            <Sentences label="글" value={h.body} onChange={(body) => put({ body })} />
            <label className="flex min-h-8 items-center gap-2 text-sm">
              <input type="radio" name="accent" className="size-4 accent-primary" checked={strong === h.id} disabled={busy} onChange={() => setAccent(h.id)} />이 소식의 숫자를 강조색으로
            </label>
          </Slot>
        );
      })}
    </Group>
  );
}

function News({ rows, items, set }: { rows: NewsRow[]; items: Item[]; set: SetList<NewsRow> }) {
  const { busy } = React.useContext(Here)!;
  const id = React.useId();
  return (
    <Group title="분야별 소식">
      {rows.map((r) => {
        const put = (next: Partial<NewsRow>) => set(swap(r.id, { ...r, ...next }));
        return (
          <Slot key={r.id} slot={`news.${r.id}`}>
            <One label="제목" value={r.title} onChange={(title) => put({ title })} />
            <Sentences label="글" value={r.body} onChange={(body) => put({ body })} />
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => set((all) => all.filter((x) => x.id !== r.id))}>
              <Trash2 aria-hidden="true" />이 소식 빼기
            </Button>
          </Slot>
        );
      })}
      {items.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Label htmlFor={id}>소식 더하기</Label>
          <Select
            id={id}
            className="w-full sm:w-80"
            value=""
            disabled={busy}
            onChange={(e) => {
              const item = items.find((i) => i.id === e.target.value);
              if (item) set((all) => [...all, newNews(all, item)]);
            }}
          >
            <option value="">고른 소식에서 고르기</option>
            {items.map((i) => (
              <option key={i.id} value={i.id}>
                {i.title}
              </option>
            ))}
          </Select>
        </div>
      )}
    </Group>
  );
}

/** 마지막 쪽에 찍히는 출처의 제목 — 사람 이름이 들었으면 여기서 뺀다. 한 줄씩 바로 저장한다 */
function SourceTitle({ item, onDirty }: { item: Item; onDirty: StepProps["onDirty"] }) {
  const { issue, busy } = React.useContext(Here)!;
  const put = useRetitle(issue.id);
  const draft = useDraft({
    issue,
    name: `title-${item.id}`,
    stored: item.title,
    onDirty,
    send: async (title, base_version) => {
      const out = await put.mutateAsync({ item: item.id, title, base_version });
      return { version: out.version, stored: out.items.find((i) => i.id === item.id)?.title ?? null };
    },
  });
  const uid = slotId(`items.${item.id}`); // [고치러 가기]·[출처 보기]가 여는 칸
  const now = draft.value!;
  const problems = issue.problems.filter((p) => p.code === "item_title" && p.slot === `items.${item.id}`);
  return (
    <li className="space-y-1.5 py-3">
      <Label htmlFor={uid}>
        <UntrustedText text={[item.outlet, item.date_label].filter(Boolean).join(" · ")} />
        <span className="sr-only"> 자료의 제목</span>
      </Label>
      {problems.length > 0 && (
        <div id={`${uid}-why`}>
          {problems.map((p, i) => (
            <UntrustedText key={i} as="p" className="text-sm font-medium text-destructive" text={p.text} />
          ))}
        </div>
      )}
      {item.retitled && item.title_before && (
        <p className="break-words text-sm text-muted-foreground">
          빼기 전: <UntrustedText text={item.title_before} />
        </p>
      )}
      <div className="flex gap-2">
        <Input id={uid} aria-describedby={problems.length ? `${uid}-why` : undefined} value={now} maxLength={1000} disabled={busy} onChange={(e) => draft.edit(() => e.target.value)} />
        <Button
          variant="outline"
          aria-label={`제목 고치기 — ${item.title}`}
          disabled={busy || !draft.dirty || draft.clashes.length > 0 || !now.trim() || draft.saving}
          onClick={() => void draft.save()}
        >
          고치기
        </Button>
      </div>
      <Clashes draft={draft} place={() => "출처의 제목"} />
      <Refused error={put.error} mine />
    </li>
  );
}

function SourceTitles({ items, onDirty }: { items: Item[]; onDirty: StepProps["onDirty"] }) {
  const { issue } = React.useContext(Here)!;
  const bad = issue.problems.filter((p) => p.code === "item_title").length;
  if (!items.length) return null;
  return (
    <Group title="출처">
      <details className="rounded-lg border bg-card">
        <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 px-3 py-2 font-semibold">
          출처의 제목
          {bad > 0 && <Badge variant="destructive">고칠 것 {bad}</Badge>}
        </summary>
        <div className="border-t p-3">
          <p className="text-sm text-muted-foreground">마지막 쪽에 찍힙니다. 사람 이름과 직함이 들어 있으면 빼 주십시오. 말을 빼는 것만 할 수 있습니다. 새 말을 넣거나 차례를 바꿀 수 없고, 수나 뜻이 달라지는 말은 뺄 수 없습니다.</p>
          <ul className="divide-y" aria-label="출처의 제목">
            {items.map((i) => (
              <SourceTitle key={i.id} item={i} onDirty={onDirty} />
            ))}
          </ul>
        </div>
      </details>
    </Group>
  );
}

function WeeklyFields({ content: c, edit }: { content: Weekly; edit: (change: (c: Weekly) => Weekly) => void }) {
  const lead = (next: Partial<Weekly["lead"]>) => edit((x) => ({ ...x, lead: { ...x.lead, ...next } }));
  const { meaning } = c.lead;
  const stored = React.useContext(Here)!.issue.content as Weekly;
  return (
    <Group title="핵심 기사">
      <Slot slot="lead.title">
        <One label="제목" value={c.lead.title} onChange={(title) => lead({ title })} />
      </Slot>
      <Slot slot="lead.body">
        <Sentences label="글" value={c.lead.body} onChange={(body) => lead({ body })} />
      </Slot>
      <Slot slot="lead.diagram">
        <DiagramFields value={c.lead.diagram} onChange={(diagram) => lead({ diagram })} />
      </Slot>
      <Slot slot="lead.figure">
        <Figure value={c.lead.figure} onChange={(figure) => lead({ figure })} />
        <Sentences label="숫자의 설명" value={c.lead.figure_note} onChange={(figure_note) => lead({ figure_note })} />
      </Slot>
      <Slot slot="lead.meaning">
        <Confirm slot="lead.meaning" checked={stored.lead.meaning.checked} />
        <Text label="소제목" value={meaning.heading} onChange={(heading) => lead({ meaning: { ...meaning, heading } })} />
        <Sentences label="글" value={meaning.sentences} onChange={(sentences) => lead({ meaning: { ...meaning, sentences } })} />
      </Slot>
    </Group>
  );
}

function Note({ slot, value, onChange }: { slot: string; value: NoteBlock; onChange: (n: NoteBlock) => void }) {
  const { busy } = React.useContext(Here)!;
  return (
    <Slot slot={slot}>
      <One label="제목" value={value.title} onChange={(title) => onChange({ ...value, title })} />
      <Sentences label="글" value={value.body} onChange={(body) => onChange({ ...value, body })} />
      <label className="flex min-h-8 items-center gap-2 text-sm">
        <Checkbox checked={value.limit} disabled={busy} onChange={(e) => onChange({ ...value, limit: e.target.checked })} />
        한계나 반대되는 결과를 적은 글
      </label>
    </Slot>
  );
}

/** 쪽에 맞추느라 앱이 내린 글 — 하나씩 제자리에 돌려놓는다 */
function LoweredText() {
  const { issue, busy, dirty } = React.useContext(Here)!;
  const back = usePutBack(issue.id);
  if (!issue.lowered.length) return null;
  return (
    <Group title="쪽에 맞추느라 내린 글">
      <p className="text-sm text-muted-foreground">다시 넣으면 쪽을 넘칠 수 있습니다. 넣은 뒤 [넘친 칸까지 점검하기]를 눌러 주십시오.{dirty && " 고친 글을 저장하면 누를 수 있습니다."}</p>
      <ul className="divide-y rounded-lg border bg-card px-3" aria-label="쪽에 맞추느라 내린 글">
        {issue.lowered.map((x) => (
          <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span className="min-w-0 flex-1 basis-52 break-words">
              <span className="font-medium">{x.label}</span> <UntrustedText text={x.text} />
            </span>
            <Button size="sm" variant="outline" aria-label={`다시 넣기 — ${x.label} ${x.text}`} disabled={busy || dirty || back.isPending} onClick={() => back.mutate({ base_version: issue.version, piece: x.id })}>
              다시 넣기
            </Button>
          </li>
        ))}
      </ul>
      <Refused error={back.error} />
    </Group>
  );
}

function MonthlyFields({ content: c, edit, most }: { content: Monthly; /** 과제 제안의 상한 */ most: number; edit: (change: (c: Monthly) => Monthly) => void }) {
  const { issue, busy } = React.useContext(Here)!;
  const stored = issue.content as Monthly;
  const deep = (next: Partial<Monthly["deep"]>) => edit((x) => ({ ...x, deep: { ...x.deep, ...next } }));
  const labels = new Map(issue.weeks.map((w) => [w.start, w.label]));
  return (
    <>
      <Group title="한 달의 흐름">
        <Slot slot="flow" name="흐름의 머리글">
          <Sentences label="글" value={c.flow.lead} onChange={(lead) => edit((x) => ({ ...x, flow: { ...x.flow, lead } }))} />
        </Slot>
        {c.flow.weeks.map((w) => (
          <Slot key={w.start} slot={`flow.${w.start}`} name={labels.get(w.start)}>
            <Rows
              label="줄"
              value={w.lines}
              max={10}
              make={() => ({ day: null, text: newSentence(), strong: false, happened: false })}
              onChange={(lines) => edit((x) => ({ ...x, flow: { ...x.flow, weeks: x.flow.weeks.map((y) => (y.start === w.start ? { ...y, lines } : y)) } }))}
            >
              {(line, set, name) => (
                <>
                  <One label={name} value={line.text} onChange={(text) => set({ ...line, text })} />
                  <label className="flex min-h-8 items-center gap-2 text-sm">
                    <Checkbox checked={line.strong} disabled={busy} onChange={(e) => set({ ...line, strong: e.target.checked })} />
                    중요한 소식(굵게)
                  </label>
                </>
              )}
            </Rows>
            <p className="text-xs text-muted-foreground">날짜는 출처의 발행일로 앱이 적습니다.</p>
          </Slot>
        ))}
      </Group>
      <Group title="심층 주제">
        <Slot slot="deep.title">
          <One label="제목" value={c.deep.title} onChange={(title) => deep({ title })} />
        </Slot>
        <Slot slot="deep.body">
          <Sentences label="글" value={c.deep.body} onChange={(body) => deep({ body })} />
        </Slot>
        {c.deep.stages.map((s) => {
          const put = (next: Partial<typeof s>) => deep({ stages: c.deep.stages.map((x) => (x.id === s.id ? { ...x, ...next } : x)) });
          return (
            <Slot key={s.id} slot={`deep.stages.${s.id}`}>
              <Text label="단계 이름" value={s.name} onChange={(name) => put({ name })} />
              <Text label="단계 설명" value={s.note} onChange={(note) => put({ note })} />
              <Rows label="사례" value={s.cases} max={6} make={() => ({ name: "", text: newSentence() })} onChange={(cases) => put({ cases })}>
                {(k, set, name) => (
                  <>
                    <Text label={`${name} 이름`} value={k.name} onChange={(v) => set({ ...k, name: v })} />
                    <One label={`${name} 글`} value={k.text} onChange={(text) => set({ ...k, text })} />
                  </>
                )}
              </Rows>
            </Slot>
          );
        })}
        {c.deep.diagrams.map((d, i) => (
          <Slot key={i} slot={`deep.diagram${i + 1}`}>
            <DiagramFields value={d} onChange={(next) => deep({ diagrams: c.deep.diagrams.map((x, n) => (n === i ? next : x)) })} />
          </Slot>
        ))}
        <Note slot="deep.dark" value={c.deep.dark} onChange={(dark) => deep({ dark })} />
        {c.deep.notes.map((n) => (
          <Note key={n.id} slot={`deep.notes.${n.id}`} value={n} onChange={(next) => deep({ notes: swap(n.id, next)(c.deep.notes) })} />
        ))}
      </Group>
      <Group title="시사점과 과제 제안">
        <Slot slot="insights">
          {stored.insights.length > 0 && <Confirm slot="insights" checked={stored.insights_checked ?? false} after="글을 고쳐 저장하면 확인한 것으로 봅니다." />}
          <Sentences label="시사점" value={c.insights} onChange={(insights) => edit((x) => ({ ...x, insights }))} />
        </Slot>
        {c.proposals.map((p) => {
          const put = (next: Partial<typeof p>) => edit((x) => ({ ...x, proposals: swap(p.id, { ...p, ...next })(x.proposals) }));
          const saved = stored.proposals.find((x) => x.id === p.id);
          return (
            <Slot key={p.id} slot={`proposals.${p.id}`}>
              <Confirm slot={`proposals.${p.id}`} checked={saved?.checked ?? false} />
              <Text label="과제 이름" value={p.title} onChange={(title) => put({ title })} />
              <Sentences label="근거" value={p.basis} onChange={(basis) => put({ basis })} />
              <Text label="할 일" rows={3} value={p.work} onChange={(work) => put({ work })} />
              <Text label="쓰임" rows={2} value={p.use} onChange={(use) => put({ use })} />
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => edit((x) => ({ ...x, proposals: x.proposals.filter((y) => y.id !== p.id) }))}>
                <Trash2 aria-hidden="true" />이 제안 빼기
              </Button>
            </Slot>
          );
        })}
        <Button
          size="sm"
          variant="ghost"
          disabled={busy || c.proposals.length >= most}
          onClick={() => edit((x) => ({ ...x, proposals: [...x.proposals, { id: newProposalId(x.proposals), title: "", basis: [newSentence()], work: "", use: "", ai_proposal: true, checked: false }] }))}
        >
          <Plus aria-hidden="true" />
          과제 제안 더하기
        </Button>
        {c.proposals.length >= most && <p className="text-sm text-muted-foreground">과제 제안은 {most}건까지 싣습니다.</p>}
      </Group>
    </>
  );
}

export function EditStep({ issue, about, busy, goTo, draft, refusal, shown, onDirty }: StepProps & { draft: Draft<Content>; /** 본문 저장이 거절된 까닭 */ refusal: unknown; shown: boolean }) {
  const items = React.useMemo(() => pickedItems(issue), [issue]);
  const picked = React.useMemo(() => ({ items, off: busy }), [items, busy]);
  const here = React.useMemo(() => ({ issue, busy, dirty: draft.dirty }), [issue, busy, draft.dirty]);
  // 거절된 까닭은 그 뒤에 저장이 되면 지운다. 고치는 동안에는 남겨 둔다
  const refused = problemsOf(refusal);
  const c = draft.value;
  if (!c) {
    return (
      <div className="space-y-3">
        <p className="text-sm">아직 글이 없습니다. 소식을 고르고 글과 도해 초안을 써 주십시오.</p>
        <Button variant="outline" onClick={() => goTo("pick")}>
          소식 고르러 가기
        </Button>
      </div>
    );
  }
  const titleOf = (id: string) => issue.items.find((i) => i.id === id)?.title ?? c.highlights.find((h) => h.id === id)?.title.text;
  const edit = <T extends Content>(change: (x: T) => T) => draft.edit((x) => change(x as T));
  const used = new Set(c.news.flatMap((r) => [r.title, ...r.body]).flatMap((s) => s.sources));
  const spare = items.filter((i) => !used.has(i.id));
  return (
    <Here.Provider value={here}>
      <Picked.Provider value={picked}>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
          <div className="min-w-0 space-y-5">
            <p className="text-sm text-muted-foreground">칸을 눌러 열고 고칩니다. 문장마다 출처가 있어야 하고, 출처에 없는 수는 저장되지 않습니다.</p>
            <Highlights rows={c.highlights} accent={c.accent} set={(change) => edit((x) => ({ ...x, highlights: change(x.highlights) }))} setAccent={(accent) => edit((x) => ({ ...x, accent }))} />
            {c.kind === "weekly" ? <WeeklyFields content={c} edit={edit} /> : <MonthlyFields content={c} edit={edit} most={about.limits.month_proposals} />}
            <News rows={c.news} items={spare} set={(change) => edit((x) => ({ ...x, news: change(x.news) }))} />
            <LoweredText />
            <SourceTitles items={items} onDirty={onDirty} />
            <div className="sticky bottom-0 z-10 space-y-2 border-t bg-background py-3">
              <Clashes draft={draft} place={(path) => placeOf(path, c, issue.slots)} names={titleOf} />
              {refused.length ? <ProblemList problems={refused} label="저장하지 못한 까닭" /> : <Refused error={refusal} mine />}
              <div className="flex flex-wrap items-center gap-3">
                <Act why={busy ? BUSY : draft.clashes.length > 0 && "겹친 칸을 먼저 정해 주십시오."} disabled={!draft.dirty} pending={draft.saving} onClick={() => void draft.save()}>
                  {draft.saving ? "저장하는 중…" : "저장"}
                </Act>
                <span role="status" className="text-sm text-muted-foreground">
                  {draft.dirty ? "저장하지 않은 글이 있습니다" : "모두 저장됨"}
                </span>
                <Button variant="outline" onClick={() => goTo("fix")}>
                  다음: 확정하고 발행
                </Button>
              </div>
            </div>
          </div>
          <aside aria-label="쪽 보기" className="min-w-0 lg:sticky lg:top-20 lg:self-start">
            {shown && <Pages beside src={pagesUrl(issue.id, { edition: null, version: issue.version })} title={`${issue.kind_label} ${issue.period_label} 쪽 보기`} />}
            <p className="mt-1 text-xs text-muted-foreground">저장한 글로 그린 쪽입니다.</p>
          </aside>
        </div>
      </Picked.Provider>
    </Here.Provider>
  );
}
