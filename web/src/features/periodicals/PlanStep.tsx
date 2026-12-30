/** 핵심과 심층 주제 고르기(월간) — 후보를 받아 핵심 몇 가지와 심층 주제 하나를 고른다 */
import * as React from "react";
import { Sparkles } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Act, BUSY } from "./Act";
import { useJobAction, usePicks, usePlan, type Plan } from "./api";
import { ItemText } from "./Items";
import type { StepProps } from "./Maker";
import { same } from "./model";
import { WriteButton } from "./WriteButton";

const chosen = (p: Plan | null) => ({ picks: p?.picks ?? [], topic: p?.topic ?? "" });

export function PlanStep({ issue, about, busy, onDirty, goTo, unsavedText }: StepProps & { unsavedText: boolean }) {
  const ask = useJobAction(issue.id);
  const save = usePlan(issue.id);
  const items = usePicks(issue.id);
  const most = about.limits.month_highlights;
  const { plan } = issue;
  const stored = chosen(plan);
  // 후보를 새로 받으면 고르던 것은 뜻이 없어진다
  const key = JSON.stringify([plan?.highlights, plan?.topics]);
  const [mine, setMine] = React.useState<{ key: string; value: typeof stored } | null>(null);
  const now = mine?.key === key ? mine.value : stored;
  const dirty = !same(now, stored);
  React.useEffect(() => onDirty("plan", dirty), [dirty, onDirty]);
  const set = (value: typeof stored) => setMine({ key, value });
  const send = async () => {
    if (!dirty) return true;
    return save.mutateAsync({ base_version: issue.version, ...now }).then(
      () => true,
      () => false,
    );
  };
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
        <ProblemBanner error={items.error} />
      </details>
      <Act variant={plan ? "outline" : "default"} why={busy ? BUSY : !issue.picks.length && "먼저 소식을 모아 주십시오."} disabled={ask.isPending} onClick={() => ask.mutate({ do: "plan" })}>
        <Sparkles aria-hidden="true" />
        {plan ? "후보 다시 받기" : "AI에게 후보 받기"}
      </Act>
      <ProblemBanner error={ask.error} />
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
                  <Checkbox checked={on} disabled={!on && now.picks.length >= most} onChange={(e) => set({ ...now, picks: e.target.checked ? [...now.picks, h.id] : now.picks.filter((x) => x !== h.id) })} />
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
                <input type="radio" name="deep-topic" className="mt-0.5 size-5 shrink-0 accent-primary" checked={now.topic === t.id} onChange={() => set({ ...now, topic: t.id })} />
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
      <ProblemBanner error={save.error} />
      <div className="flex flex-wrap items-start gap-3">
        <Button variant="outline" disabled={!dirty || busy || save.isPending} onClick={() => void send()}>
          고르기 저장
        </Button>
        <WriteButton issue={issue} busy={busy} unsavedText={unsavedText} why={why} before={send} />
        {issue.content && (
          <Button variant="outline" onClick={() => goTo("cover")}>
            다음: 표지 고르기
          </Button>
        )}
      </div>
    </div>
  );
}
