/** 연구 칸과 시사점의 글을 고치는 칸(ADR 0150) — 연구 한 건의 글은 그 연구만 출처로 단다. */
import * as React from "react";
import { Trash2 } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import type { Monthly, StudyBox } from "./api";
import { One, Sentences, Text } from "./Fields";
import { Here, swap } from "./here";
import { Picked } from "./picked";
import { Confirm, Group, Slot } from "./slots";

/** 출처로 고를 수 있는 것 — 이 호의 소식과 연구 모두, 또는 연구 하나 */
function Only({ only, children }: { only?: string; children: React.ReactNode }) {
  const { issue } = React.useContext(Here)!;
  const { items, off } = React.useContext(Picked);
  const value = React.useMemo(() => {
    const all = [...items, ...issue.studies];
    return { items: only ? all.filter((i) => i.id === only) : all, off };
  }, [items, issue.studies, off, only]);
  return <Picked.Provider value={value}>{children}</Picked.Provider>;
}

export function StudyFields({ slot, value, onChange }: { slot: string; value: StudyBox | null; onChange: (next: StudyBox | null) => void }) {
  const { issue, busy } = React.useContext(Here)!;
  const by = new Map(issue.studies.map((i) => [i.id, i]));
  return (
    <Slot slot={slot} name="연구 칸">
      {!value && <p className="text-sm text-muted-foreground">연구 칸이 없습니다. 위의 ‘연구 후보 고르기’에서 고르면 글이 들어갑니다.</p>}
      {value && (
        <>
          <Text label="주제어" value={value.topic} onChange={(topic) => onChange({ ...value, topic })} />
          {value.entries.map((e, n) => {
            const put = (next: Partial<typeof e>) => onChange({ ...value, entries: swap(e.id, { ...e, ...next })(value.entries) });
            const name = by.get(e.item)?.title ?? "없어진 연구";
            return (
              <section key={e.id} aria-label={`연구 ${n + 1}`} className="space-y-2 rounded-md border p-3">
                <UntrustedText as="p" className="break-words text-sm font-semibold" text={name} />
                <Only only={e.item}>
                  <One label="제목" value={e.title} onChange={(title) => put({ title })} />
                  <Sentences label="글" value={e.body} onChange={(body) => put({ body })} />
                </Only>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => onChange({ ...value, entries: value.entries.filter((x) => x.id !== e.id) })}>
                  <Trash2 aria-hidden="true" />이 연구 빼기
                </Button>
              </section>
            );
          })}
          <p className="text-sm text-muted-foreground">두 건보다 적으면 이 칸은 찍히지 않습니다.</p>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => onChange(null)}>
            <Trash2 aria-hidden="true" />
            연구 칸 빼기
          </Button>
        </>
      )}
    </Slot>
  );
}

export function ImplicationFields({ content: c, edit }: { content: Monthly; edit: (change: (c: Monthly) => Monthly) => void }) {
  const { issue, busy } = React.useContext(Here)!;
  const stored = (issue.content as Monthly).implications;
  const own = c.implications;
  if (!own?.rows.length) {
    return (
      <Group title="시사점">
        <p className="text-sm text-muted-foreground">시사점이 없습니다. 위의 ‘시사점 고르기’에서 두세 개를 골라 주십시오.</p>
      </Group>
    );
  }
  const put = (next: Partial<typeof own>) => edit((x) => ({ ...x, implications: x.implications && { ...x.implications, ...next } }));
  return (
    <Group title="시사점">
      <Slot slot="implications" name="앞글">
        <Text label="앞말" value={own.lead} onChange={(lead) => put({ lead })} />
        <Text label="굵게 찍는 문장" value={own.point} onChange={(point) => put({ point })} />
      </Slot>
      {own.rows.map((r) => {
        const row = (next: Partial<typeof r>) => put({ rows: swap(r.id, { ...r, ...next })(own.rows) });
        const slot = `implications.${r.id}`;
        return (
          <Slot key={r.id} slot={slot}>
            <Confirm slot={slot} checked={stored?.rows.find((x) => x.id === r.id)?.checked ?? false} />
            <Text label="제목" value={r.title} onChange={(title) => row({ title })} />
            <Only>
              {r.facts.map((f, n) => {
                const fact = (next: Partial<typeof f>) => row({ facts: r.facts.map((x, i) => (i === n ? { ...x, ...next } : x)) });
                return (
                  <section key={n} aria-label={`사실 ${n + 1}`} className="space-y-2 rounded-md border p-3">
                    <Text label={`사실 ${n + 1} 이름`} value={f.label} onChange={(label) => fact({ label })} />
                    <One label={`사실 ${n + 1}`} value={f.text} onChange={(text) => fact({ text })} />
                  </section>
                );
              })}
            </Only>
            <Text label="뜻하는 바" rows={3} value={r.reading} onChange={(reading) => row({ reading })} />
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => put({ rows: own.rows.filter((x) => x.id !== r.id) })}>
              <Trash2 aria-hidden="true" />이 시사점 빼기
            </Button>
          </Slot>
        );
      })}
    </Group>
  );
}
