/** 핵심과 심층 주제 고르기(월간) — 후보를 받아 핵심 몇 가지와 심층 주제 하나를 고른다 */
import { Sparkles } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Act, BUSY } from "./Act";
import { useJobAction, usePicks, usePlan, type Plan } from "./api";
import { ItemText } from "./Items";
import type { StepProps } from "./Maker";
import { Clashes, Refused } from "./Unsaved";
import { useDraft } from "./useDraft";
import { WriteButton } from "./WriteButton";

const chosen = (p: Plan | null) => ({ on: Object.fromEntries((p?.highlights ?? []).map((h) => [h.id, !!p?.picks.includes(h.id)])), topic: p?.topic ?? "" });

export function PlanStep({ issue, about, busy, onDirty, goTo, unsavedText }: StepProps & { unsavedText: boolean }) {
  const ask = useJobAction(issue.id);
  const save = usePlan(issue.id);
  const items = usePicks(issue.id);
  const most = about.limits.month_highlights;
  const { plan } = issue;
  const picksOf = (on: Record<string, boolean>) => [...new Set([...(plan?.picks ?? []), ...Object.keys(on)])].filter((id) => on[id]);
  const draft = useDraft({
    issue,
    name: "plan",
    stored: chosen(plan),
    onDirty,
    // 후보를 새로 받으면 고르던 것은 뜻이 없어진다
    era: JSON.stringify([plan?.highlights, plan?.topics]),
    send: async ({ on, topic }, base_version) => {
      const out = await save.mutateAsync({ base_version, picks: picksOf(on), topic });
      return { version: out.version, stored: chosen(out.plan) };
    },
  });
  const { on: picked, topic } = draft.value!;
  const now = { picks: picksOf(picked), topic };
  const { dirty } = draft;
  const by = new Map(issue.items.map((i) => [i.id, i]));
  const from = (ids: string[]) => ids.map((i) => by.get(i)?.source_line).filter(Boolean).join(" / ");
  const why = !plan ? "먼저 후보를 받아 주십시오." : !now.picks.length ? "핵심을 하나 이상 골라 주십시오." : !now.topic && "심층 주제를 골라 주십시오.";
  const toggle = (id: string, on: boolean) => items.mutate({ base_version: issue.version, lead: "", picks: on ? [...issue.picks, id] : issue.picks.filter((i) => i !== id) });
  return (
    <div className="space-y-4">
      <details className="rounded-lg border p-3">
        <summary className="min-h-8 cursor-pointer font-semibold">
          모은 소식 {issue.items.length}건 가운데 {issue.picks.length}건을 씁니다
        </summary>
        <ul className="divide-y" aria-label="모은 소식">
          {issue.items.map((i) => (
            <li key={i.id} className="flex gap-3 py-3">
              <Checkbox className="mt-0.5" checked={issue.picks.includes(i.id)} disabled={busy || items.isPending} aria-label={`싣기 — ${i.title}`} onChange={(e) => toggle(i.id, e.target.checked)} />
              <ItemText item={i} about={about} />
            </li>
          ))}
        </ul>
        <Refused error={items.error} />
      </details>
      <Act variant={plan ? "outline" : "default"} why={busy ? BUSY : !issue.picks.length && "먼저 소식을 모아 주십시오."} disabled={ask.isPending} onClick={() => ask.mutate({ do: "plan" })}>
        <Sparkles aria-hidden="true" />
        {plan ? "후보 다시 받기" : "AI에게 후보 받기"}
      </Act>
      <Refused error={ask.error} />
      {plan && (
        <>
          <fieldset disabled={busy} className="space-y-2">
            <legend className="font-bold">
              이달의 핵심 <span className="font-normal text-muted-foreground">({now.picks.length}/{most}가지)</span>
            </legend>
            {plan.highlights.map((h) => {
              const on = now.picks.includes(h.id);
              return (
                <label key={h.id} className="flex gap-3 rounded-lg border p-3 text-sm has-checked:border-primary/40 has-checked:bg-primary-soft/30">
                  <Checkbox checked={on} disabled={!on && now.picks.length >= most} onChange={(e) => draft.edit((x) => ({ ...x, on: { ...x.on, [h.id]: e.target.checked } }))} />
                  <span className="min-w-0 space-y-1">
                    <UntrustedText as="span" className="block text-base font-semibold" text={h.title} />
                    <UntrustedText as="span" className="block" text={h.reason} />
                    <UntrustedText as="span" className="block break-words text-muted-foreground" text={from(h.items)} />
                  </span>
                </label>
              );
            })}
          </fieldset>
          <fieldset disabled={busy} className="space-y-2">
            <legend className="font-bold">심층 주제 하나</legend>
            {plan.topics.map((t) => (
              <label key={t.id} className="flex gap-3 rounded-lg border p-3 text-sm has-checked:border-primary/40 has-checked:bg-primary-soft/30">
                <input type="radio" name="deep-topic" className="mt-0.5 size-5 shrink-0 accent-primary" checked={now.topic === t.id} onChange={() => draft.edit((x) => ({ ...x, topic: t.id }))} />
                <span className="min-w-0 space-y-1">
                  <UntrustedText as="span" className="block text-base font-semibold" text={t.title} />
                  <UntrustedText as="span" className="block" text={t.reason} />
                  <UntrustedText as="span" className="block break-words text-muted-foreground" text={from(t.items)} />
                </span>
              </label>
            ))}
          </fieldset>
        </>
      )}
      <Clashes draft={draft} place={() => "심층 주제"} names={(id) => plan?.topics.find((t) => t.id === id)?.title} />
      <Refused error={save.error} mine />
      <div className="flex flex-wrap items-start gap-3">
        <Button variant="outline" disabled={!dirty || busy || draft.saving || draft.clashes.length > 0} onClick={() => void draft.save()}>
          고르기 저장
        </Button>
        <WriteButton issue={issue} busy={busy} unsavedText={unsavedText} why={why} before={draft.save} />
        {issue.content && (
          <Button variant="outline" onClick={() => goTo("cover")}>
            다음: 표지 고르기
          </Button>
        )}
      </div>
    </div>
  );
}
