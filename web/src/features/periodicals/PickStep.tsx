/** 소식 고르기(주간) — 실을 소식과 핵심 기사 하나 */
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Act, BUSY } from "./Act";
import { usePicks, type MakeIssue } from "./api";
import { ItemText } from "./Items";
import type { StepProps } from "./Maker";
import { Clashes, Refused } from "./Unsaved";
import { useDraft } from "./useDraft";
import { WriteButton } from "./WriteButton";

/** 자료마다 실을지 — 다른 화면이 고른 것과 자료마다 합칠 수 있게 목록이 아니라 표로 든다 */
const chosen = ({ items, picks, lead }: MakeIssue) => ({ on: Object.fromEntries(items.map((i) => [i.id, picks.includes(i.id)])), lead });

export function PickStep({ issue, about, busy, onDirty, goTo, unsavedText }: StepProps & { unsavedText: boolean }) {
  const save = usePicks(issue.id);
  // 고른 차례를 지킨다 — 새로 고른 것은 뒤에
  const picksOf = (on: Record<string, boolean>) => [...new Set([...issue.picks, ...issue.items.map((i) => i.id)])].filter((id) => on[id]);
  const draft = useDraft({
    issue,
    name: "picks",
    stored: chosen(issue),
    onDirty,
    send: async ({ on, lead }, base_version) => {
      const out = await save.mutateAsync({ base_version, picks: picksOf(on), lead: on[lead] ? lead : "" });
      return { version: out.version, stored: chosen(out) };
    },
  });
  const { on: picked, lead: first } = draft.value!;
  const now = { picks: picksOf(picked), lead: picked[first] ? first : "" };
  const { dirty } = draft;
  const toggle = (id: string, on: boolean) => draft.edit((x) => ({ on: { ...x.on, [id]: on }, lead: !on && x.lead === id ? "" : x.lead }));
  const lanes = about.lanes.map((l) => ({ ...l, items: issue.items.filter((i) => i.lane === l.id) }));
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        실을 소식을 고르고, 그중 하나를 핵심 기사로 정합니다. 앱이 먼저 골라 둔 것에서 시작합니다. 핵심 기사를 정하지 않으면 AI가 고릅니다.
      </p>
      {lanes.map((lane) => (
        <section key={lane.id} aria-label={lane.label} className="space-y-2">
          <h3 className="font-bold">
            {lane.label} <span className="font-normal text-muted-foreground">{lane.items.length}건</span>
          </h3>
          {lane.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">고를 소식이 없습니다.</p>
          ) : (
            <ul className="space-y-2">
              {lane.items.map((i) => {
                const on = now.picks.includes(i.id);
                return (
                  <li key={i.id} className={on ? "rounded-lg border border-primary/40 bg-primary-soft/30 p-3" : "rounded-lg border p-3"}>
                    <div className="flex gap-3">
                      <Checkbox className="mt-0.5" checked={on} disabled={busy} aria-label={`싣기 — ${i.title}`} onChange={(e) => toggle(i.id, e.target.checked)} />
                      <div className="min-w-0 flex-1 space-y-2">
                        <ItemText item={i} about={about} />
                        {on && (
                          <label className="flex min-h-8 w-fit items-center gap-1.5 text-sm font-medium">
                            <input type="radio" name="lead" className="size-4 accent-primary" checked={now.lead === i.id} disabled={busy} onChange={() => draft.edit((x) => ({ ...x, lead: i.id }))} />
                            핵심 기사로
                          </label>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      ))}
      <div className="sticky bottom-0 z-10 -mx-4 space-y-2 border-t bg-background px-4 py-3">
        <Clashes draft={draft} place={() => "핵심 기사"} names={(id) => issue.items.find((i) => i.id === id)?.title} />
        <Refused error={save.error} mine />
        <div className="flex flex-wrap items-start gap-3">
          <span className="self-center text-sm font-semibold" role="status">
            {now.picks.length}건 고름{dirty ? " · 저장 전" : ""}
          </span>
          <Act variant="outline" why={busy ? dirty && BUSY : draft.clashes.length > 0 && "겹친 칸을 먼저 정해 주십시오."} disabled={!dirty} pending={draft.saving} onClick={() => void draft.save()}>
            고르기 저장
          </Act>
          <WriteButton issue={issue} busy={busy} unsavedText={unsavedText} why={now.picks.length === 0 && "소식을 하나 이상 골라 주십시오."} before={draft.save} />
          {issue.content && (
            <Button variant="outline" onClick={() => goTo("cover")}>
              다음: 표지 고르기
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
