/** 분야마다 한 쪽 — 쪽의 차례대로. 한 쪽은 접어 두고, 열면 종이의 칸이 차례로 있다(ADR 0149).
 *  맞는 수나 도해가 없으면 비워 둔다. 빈 칸은 종이에 찍히지 않는다. */
import * as React from "react";
import { Plus, Trash2 } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useItemField, type About, type Content, type FieldPage, type Item, type Kind } from "./api";
import { DiagramFields, Figure, One, Rows, Sentences, Text } from "./Fields";
import { labelOf, newSentence, pageSentences, pickedItems } from "./model";
import { Here } from "./here";
import { StudyFields } from "./Research";
import { Confirm, Group, NewsSlots, Slot } from "./slots";
import { Refused } from "./Unsaved";

type SetPages = (change: (pages: FieldPage[]) => FieldPage[]) => void;

function Page({ page: p, stored, others, kind, name, items, most, set }: { page: FieldPage; stored: FieldPage | undefined; /** 모든 분야의 '그 밖의 소식' */ others: FieldPage["others"]; kind: Kind; name: string; items: Item[]; most: number; set: SetPages }) {
  const { issue, busy } = React.useContext(Here)!;
  const change = (next: (page: FieldPage) => Partial<FieldPage>) => set((all) => all.map((x) => (x.field === p.field ? { ...x, ...next(x) } : x)));
  const put = (next: Partial<FieldPage>) => change(() => next);
  const at = (part: string) => `fields.${p.field}.${part}`;
  const problems = issue.problems.filter((x) => x.slot.startsWith(at(""))).length;
  const empty = !p.summary.text && !pageSentences(p).some((s) => s.text);
  const { meaning, diagram } = p;
  return (
    <details className="rounded-lg border bg-muted/30" data-testid={`field-${p.field}`}>
      <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 px-3 py-2 font-bold">
        {name}
        {empty && <Badge variant="secondary">실린 소식 없음</Badge>}
        {problems > 0 && <Badge variant="destructive">고칠 것 {problems}</Badge>}
        {stored?.meaning && !stored.meaning.checked && <Badge variant="warning">의미 확인 전</Badge>}
      </summary>
      <div className="space-y-2 border-t p-2 sm:p-3">
        {empty && (
          <p className="text-sm text-muted-foreground">
            {issue.items.some((i) => i.field === p.field && issue.picks.includes(i.id)) ? "이 분야로 고른 소식이 있지만 아직 글이 없습니다." : "이 분야로 고른 소식이 없습니다. 이대로 두면 종이에는 자료가 없는 까닭과 찾아본 자료원이 찍힙니다."}
          </p>
        )}
        <Slot slot={at("summary")} name="한 문장 요약">
          <One label="요약" value={p.summary} onChange={(summary) => put({ summary })} />
        </Slot>
        <Slot slot={at("figure")} name="큰 숫자">
          <p className="text-sm text-muted-foreground">맞는 수가 없으면 비워 둡니다. 빈 칸은 찍히지 않습니다.</p>
          <Figure value={p.figure} onChange={(figure) => put({ figure })} />
          <Sentences label="숫자의 설명" value={p.figure_note} onChange={(figure_note) => put({ figure_note })} />
        </Slot>
        <Slot slot={at("main")} name="대표 소식">
          <One label="제목" value={p.title} onChange={(title) => put({ title })} />
          <Sentences label="글" value={p.body} onChange={(body) => put({ body })} />
        </Slot>
        <Slot slot={at("diagram")} name="도해">
          {!diagram && <p className="text-sm text-muted-foreground">맞는 도해가 없으면 만들지 않습니다.</p>}
          <DiagramFields value={diagram} onChange={(next) => put({ diagram: next })} />
          {diagram && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => put({ diagram: null })}>
              <Trash2 aria-hidden="true" />
              도해 빼기
            </Button>
          )}
        </Slot>
        <section aria-label={`${name} 그 밖의 소식`} className="space-y-2">
          <h4 className="pt-1 text-sm font-semibold">그 밖의 소식</h4>
          <NewsSlots rows={p.others} all={others} items={items} more={p.others.length < most} set={(next) => change((x) => ({ others: next(x.others) }))} slotOf={(id) => at(`others.${id}`)} />
          {p.others.length >= most && <p className="text-sm text-muted-foreground">그 밖의 소식은 {most}건까지 싣습니다.</p>}
        </section>
        <Slot slot={at("elsewhere")} name="다른 쪽에 실은 소식">
          <p className="text-sm text-muted-foreground">{kind === "weekly" ? "핵심 기사" : "심층 주제"}에 실은 소식을 한 줄로 적습니다. 쪽 번호는 앱이 붙입니다.</p>
          <Rows label="다른 쪽에 실은 소식" value={p.elsewhere} max={10} make={() => ({ text: newSentence(), where: kind === "weekly" ? ("lead" as const) : ("deep" as const) })} onChange={(elsewhere) => put({ elsewhere })}>
            {(row, next, label) => <One label={label} value={row.text} onChange={(text) => next({ ...row, text })} />}
          </Rows>
        </Slot>
        {issue.layout === "research6" ? (
          <>
            <StudyFields slot={at("research")} value={p.research} onChange={(research) => put({ research })} />
            {p.infographic && <p className="px-3 text-sm text-muted-foreground">이 쪽에는 연구 인포그래픽이 있습니다. 여기서는 고칠 수 없습니다.</p>}
          </>
        ) : (
        <Slot slot={at("meaning")} name="우리 연구원에 주는 의미">
          {!meaning && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => put({ meaning: { id: "meaning", heading: "", sentences: [newSentence()], ai_proposal: true, checked: false } })}>
              <Plus aria-hidden="true" />
              의미 적기
            </Button>
          )}
          {meaning && (
            <>
              {stored?.meaning && <Confirm slot={at("meaning")} checked={stored.meaning.checked} />}
              <Text label="소제목" value={meaning.heading} onChange={(heading) => put({ meaning: { ...meaning, heading } })} />
              <Sentences label="글" value={meaning.sentences} onChange={(sentences) => put({ meaning: { ...meaning, sentences } })} />
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => put({ meaning: null })}>
                <Trash2 aria-hidden="true" />
                의미 빼기
              </Button>
            </>
          )}
        </Slot>
        )}
      </div>
    </details>
  );
}

/** 소식의 분야 — 앱이 잘못 나눈 것을 옮긴다. 바로 저장한다. 이미 쓴 글의 자리는 옮기지 않는다 */
function ItemFields() {
  const { issue, busy, dirty } = React.useContext(Here)!;
  const put = useItemField(issue.id);
  const id = React.useId();
  const items = pickedItems(issue);
  const known = new Set(issue.field_specs.map((f) => f.id));
  const lost = items.filter((i) => !known.has(i.field)).length;
  if (!items.length) return null;
  return (
    <details className="rounded-lg border bg-card">
      <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 px-3 py-2 font-semibold">
        고른 소식의 분야
        {lost > 0 && <Badge variant="warning">정하지 않은 것 {lost}</Badge>}
      </summary>
      <div className="space-y-2 border-t p-3">
        <p className="text-sm text-muted-foreground">분야를 바꾸면 바로 저장됩니다. 이미 쓴 글은 옮겨지지 않습니다.{dirty && " 고친 글을 저장하면 바꿀 수 있습니다."}</p>
        <ul className="divide-y" aria-label="고른 소식의 분야">
          {items.map((i, n) => (
            <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <Label htmlFor={`${id}-${n}`} className="min-w-0 flex-1 basis-52 break-words font-normal">
                <UntrustedText text={i.title} />
              </Label>
              <Select
                id={`${id}-${n}`}
                className="w-full sm:w-40"
                value={known.has(i.field) ? i.field : ""}
                disabled={busy || dirty || put.isPending}
                onChange={(e) => put.mutate({ base_version: issue.version, item: i.id, field: e.target.value, tags: i.tags, related: i.related.filter((x) => known.has(x)) })}
              >
                {!known.has(i.field) && <option value="">정하지 않음</option>}
                {issue.field_specs.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.label}
                  </option>
                ))}
              </Select>
            </li>
          ))}
        </ul>
        <Refused error={put.error} />
      </div>
    </details>
  );
}

export function FieldPages({ pages, kind, about, items, set }: { pages: FieldPage[]; kind: Content["kind"]; about: About; /** 아직 쓰지 않은 소식 */ items: Item[]; set: SetPages }) {
  const stored = React.useContext(Here)!.issue.content?.field_pages ?? [];
  const others = pages.flatMap((p) => p.others);
  return (
    <Group title="분야별 쪽">
      <ItemFields />
      {pages.map((p) => (
        <Page
          key={p.field}
          page={p}
          stored={stored.find((x) => x.field === p.field)}
          others={others}
          kind={kind}
          name={p.label || labelOf(about.fields, p.field, "그 밖의 분야")}
          // 그 분야의 소식이 먼저
          items={[...items].sort((a, b) => Number(b.field === p.field) - Number(a.field === p.field))}
          most={about.limits.field_others ?? 10}
          set={set}
        />
      ))}
    </Group>
  );
}
