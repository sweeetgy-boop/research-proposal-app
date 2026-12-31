/** 자료 찾기 — 빠진 주 정하기(월간), 갈래마다의 결과와 연결하지 못한 자료원, 직접 넣기. */
import * as React from "react";
import { Search } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useAiCall } from "@/lib/useAiCall";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { codeOf, problemText, useAsOf, useDropItem, useKeepWeeks, useEnter, useJobAction, usePicks, useWeeks, type Entry, type Item, type MakeIssue, type Week } from "./api";
import { ItemText } from "./Items";
import type { StepProps } from "./Maker";
import { keptOf, useKeep } from "./kept";
import { enteredId, failuresOf, laneLine, labelOf, weekLine } from "./model";
import { Refused } from "./Unsaved";

function Weeks({ issue, busy }: { issue: MakeIssue; busy: boolean }) {
  const save = useWeeks(issue.id);
  // 저장하는 동안 고른 것을 먼저 보인다. 칸을 잠그면 키보드로 고르던 자리를 잃는다
  const sending = save.isPending ? new Map(save.variables.weeks.map((w) => [w.start, w.choice])) : null;
  const missing = issue.weeks.filter((w) => !w.issue);
  const shown = (w: Week) => sending?.get(w.start) ?? w.choice;
  const choose = (start: string, choice: Week["choice"]) =>
    save.mutate({ base_version: issue.version, weeks: missing.map((w) => ({ start: w.start, choice: w.start === start ? choice : shown(w) })) });
  return (
    <Card className="space-y-3 p-4">
      <h3 className="font-bold">이 달의 주간호</h3>
      {missing.length > 0 && (
        <p className="text-sm">
          아직 확정되지 않은 주가 {missing.length}개 있습니다. 주마다 자료를 새로 찾을지, 빼고 진행할지 골라 주십시오. 주간호를 확정하면 그 호를 씁니다.
        </p>
      )}
      <ul className="divide-y rounded-lg border" aria-label="이 달의 주">
        {issue.weeks.map((w) => (
          <li key={w.start} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
            <span className="min-w-0">
              <span className="font-medium">{w.label}</span>
              {!w.issue && <span className="block text-muted-foreground">{weekLine(w)}</span>}
            </span>
            {w.issue ? (
              <Badge variant="success">{weekLine(w)}</Badge>
            ) : (
              <fieldset className="flex flex-wrap gap-x-4 gap-y-1" disabled={busy}>
                <legend className="sr-only">{w.label} 정하기</legend>
                {!shown(w) && <Badge variant="warning">아직 확정되지 않은 주</Badge>}
                {(["find", "skip"] as const).map((c) => (
                  <label key={c} className="flex min-h-8 items-center gap-1.5">
                    <input type="radio" name={`week-${w.start}`} className="size-4 accent-primary" checked={shown(w) === c} onChange={() => choose(w.start, c)} />
                    {c === "find" ? "자료를 새로 찾기" : "빼고 진행"}
                  </label>
                ))}
              </fieldset>
            )}
          </li>
        ))}
      </ul>
      <Refused error={save.error} />
    </Card>
  );
}

/** 끝나지 않은 달에 만든 호 — 언제까지의 자료인지 */
function AsOf({ issue, busy }: { issue: MakeIssue; busy: boolean }) {
  const save = useAsOf(issue.id);
  if (!issue.as_of) return null;
  const locked = busy || save.isPending;
  return (
    <Card className="space-y-2 p-4">
      <h3 className="font-bold">{issue.as_of}</h3>
      <p className="text-sm">
        달이 끝나기 전에 만든 호라 표지와 마지막 쪽에 이 때를 적습니다. {issue.over ? "마지막 주의 자료까지 다시 모으면 이 표시는 지워집니다." : "자료를 다시 찾으면 그때로 바뀝니다. 달이 끝난 뒤에 지울 수 있습니다."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={locked} onClick={() => save.mutate({ base_version: issue.version, on: true })}>
          지금 기준으로 바꾸기
        </Button>
        {issue.over && (
          <Button size="sm" variant="outline" disabled={locked} onClick={() => save.mutate({ base_version: issue.version, on: false })}>
            기준 시각 지우기
          </Button>
        )}
      </div>
      <Refused error={save.error} />
    </Card>
  );
}

const BLANK: Entry = { url: "", title: "", outlet: "", published: "", lane: "", field: "", why: "", text: "" };

function EntryForm({ issue, about, busy, onDirty }: Omit<StepProps, "goTo">) {
  const first = about.lanes[0]?.id ?? "";
  const [form, setForm] = React.useState<Entry>(() => keptOf<Entry>(issue.id, "entry") ?? BLANK);
  const [said, setSaid] = React.useState<string[] | null>(null);
  const enter = useEnter(issue.id);
  const call = useAiCall((body: Entry & { base_version: number; replace: boolean }, signal) => enter(body, signal));
  const uid = React.useId();
  // 갈래와 분야는 고르기만 한 것이라 잃어도 되는 글이 아니다
  const dirty = [form.title, form.url, form.outlet, form.published, form.text, form.why].some((v) => v?.trim());
  React.useEffect(() => onDirty("entry", dirty), [dirty, onDirty]);
  useKeep(issue.id, "entry", dirty ? form : null);
  const set = (key: keyof Entry) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => {
    if (key === "url") call.reset(); // 주소를 바꾸면 '이미 넣은 기사' 물음도 옛것이다
    setForm((f) => ({ ...f, [key]: e.target.value }));
  };
  // 같은 주소를 이미 넣었으면 서버가 막고, 그때만 바꿀지 묻는다
  const again = codeOf(call.error) === "same_entry";
  const send = async (replace: boolean) => {
    setSaid(null);
    const out = await call.run({ ...form, lane: form.lane || first, base_version: issue.version, replace });
    if (!out) return;
    setForm({ ...BLANK, lane: form.lane });
    setSaid([replace ? "새로 넣은 것으로 바꿨습니다." : "자료를 넣었습니다.", ...out.notices]);
  };
  const line = (key: "url" | "title" | "outlet" | "published" | "why", label: string, extra: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <div className="space-y-1.5">
      <Label htmlFor={`${uid}-${key}`}>{label}</Label>
      <Input id={`${uid}-${key}`} value={form[key] ?? ""} disabled={call.pending} autoComplete="off" onChange={set(key)} {...extra} />
    </div>
  );
  return (
    <Card className="p-4">
      <form onSubmit={(e) => {
          e.preventDefault();
          if (!again) void send(false);
        }}
        className="space-y-3" aria-label="자료 직접 넣기">
        <div>
          <h3 className="font-bold">자료 직접 넣기</h3>
          <p className="text-sm text-muted-foreground">신문 기사처럼 앱이 찾지 못하는 자료를 넣습니다. 붙여 넣은 본문은 요약하고 수를 확인하는 데만 쓰고 저장하지 않습니다.</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {line("title", "제목", { required: true })}
          {line("url", "링크", { type: "url", inputMode: "url", placeholder: "https://" })}
          {line("outlet", "매체", { required: true })}
          {line("published", "발행일", { required: true, placeholder: "예: 2026-12-22" })}
          <div className="space-y-1.5">
            <Label htmlFor={`${uid}-lane`}>갈래</Label>
            <Select id={`${uid}-lane`} value={form.lane || first} disabled={call.pending} onChange={set("lane")}>
              {about.lanes.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label}
                </option>
              ))}
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor={`${uid}-field`}>분야</Label>
            <Select id={`${uid}-field`} value={form.field} disabled={call.pending} onChange={set("field")}>
              <option value="">앱이 정하기</option>
              {about.fields.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.label}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${uid}-text`}>참고할 본문</Label>
          <Textarea id={`${uid}-text`} rows={5} maxLength={about.limits.entry_text} value={form.text} disabled={call.pending} onChange={set("text")} aria-describedby={`${uid}-help`} />
          <p id={`${uid}-help`} className="text-xs text-muted-foreground">
            비워 두면 이 소식의 글에는 수를 쓸 수 없습니다. {about.limits.entry_text.toLocaleString()}자까지.
          </p>
        </div>
        {line("why", "기간 밖의 자료라면 넣는 까닭 (선택)", { maxLength: 100 })}
        {again ? (
          <Ask label="같은 기사 확인" yes="새로 넣은 것으로 바꾸기" disabled={busy} onYes={() => void send(true)} onNo={call.reset}>
            <UntrustedText text={problemText(call.error)} />
          </Ask>
        ) : (
          <Refused error={call.error} mine again="한 번 보고 다시 넣어 주십시오." />
        )}
        <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="요약" />
        <AiCancelledNote show={call.cancelled} />
        {said && (
          <div role="status" className="text-sm">
            {said.map((s, i) => (
              <p key={i}>{s}</p>
            ))}
          </div>
        )}
        {!call.pending && !again && (
          <Act type="submit" variant="outline" why={busy && BUSY}>
            자료 넣기
          </Act>
        )}
      </form>
    </Card>
  );
}

/** 이 호의 재료 — 실은 소식과 직접 넣은 자료. 처음에는 닫혀 있다. 직접 넣은 것은 지우고, 앱이 찾은 것은 싣지 않게 한다 */
function Used({ issue, busy }: { issue: MakeIssue; busy: boolean }) {
  const drop = useDropItem(issue.id);
  const pick = usePicks(issue.id);
  const rows = issue.items.filter((i) => i.origin === "entered" || issue.picks.includes(i.id));
  if (!rows.length) return null;
  const remove = ({ id, origin }: Item) =>
    origin === "entered"
      ? drop.mutate({ item: id, base_version: issue.version })
      : pick.mutate({ base_version: issue.version, picks: issue.picks.filter((p) => p !== id), lead: issue.lead === id ? "" : issue.lead });
  return (
    <details className="rounded-lg border bg-card p-4">
      <summary className="min-h-8 cursor-pointer font-bold">만드는 데 쓴 자료 {rows.length}건</summary>
      <ul className="divide-y" aria-label="만드는 데 쓴 자료">
        {rows.map((i) => (
          <li key={i.id} id={enteredId(i.id)} tabIndex={-1} className="flex items-start justify-between gap-3 py-3">
            <ItemText item={i} />
            <Button size="sm" variant="ghost" className="shrink-0" disabled={busy || drop.isPending || pick.isPending} aria-label={`빼기 — ${i.title}`} onClick={() => remove(i)}>
              빼기
            </Button>
          </li>
        ))}
      </ul>
      <Refused error={drop.error ?? pick.error} />
    </details>
  );
}

/** 재료로 쓴 뒤에 바뀐 주간호 — 다시 모으거나, 그때의 판 그대로 두기를 고른다 */
function ChangedWeeks({ issue, busy }: { issue: MakeIssue; busy: boolean }) {
  const keep = useKeepWeeks(issue.id);
  const nameOf = (id: string) => issue.weeks.find((w) => w.issue === id)?.label ?? id;
  const rows = issue.made_from.filter((m) => m.changed || m.kept);
  if (!rows.length) return null;
  return (
    <Card className="space-y-2 p-4">
      <h3 className="font-bold">모은 뒤에 바뀐 주간호</h3>
      <p className="text-sm text-muted-foreground">바뀐 내용을 쓰려면 아래 [다시 찾기]로 다시 모으고 글을 새로 쓰십시오. 그대로 두면 모을 때의 판으로 남습니다.</p>
      <ul className="divide-y" aria-label="바뀐 주간호">
        {rows.map((m) => (
          <li key={m.issue} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span>
              {nameOf(m.issue)} — {m.edition}판으로 모음. {m.changed ? `${m.changed}.` : "그대로 두기로 했습니다."}
            </span>
            {m.changed && (
              <Button size="sm" variant="outline" aria-label={`그대로 두기 — ${nameOf(m.issue)}`} disabled={busy || keep.isPending} onClick={() => keep.mutate({ base_version: issue.version, issues: [m.issue] })}>
                그대로 두기
              </Button>
            )}
          </li>
        ))}
      </ul>
      <Refused error={keep.error} />
    </Card>
  );
}

export function FindStep(props: StepProps) {
  const { issue, about, busy, goTo } = props;
  const find = useJobAction(issue.id);
  const monthly = issue.kind === "monthly";
  const looked = issue.steps.some((s) => s.key === "find" && s.state === "done") || issue.made_from.length > 0;
  const undecided = issue.weeks.some((w) => !w.issue && !w.choice);
  const failed = [...new Set(issue.lanes.flatMap((l) => failuresOf(l, about)))];
  const off = about.sources.filter((s) => !s.enabled);
  return (
    <div className="space-y-4">
      <AsOf issue={issue} busy={busy} />
      {monthly && <Weeks issue={issue} busy={busy} />}
      {monthly && <ChangedWeeks issue={issue} busy={busy} />}
      <Card className="space-y-3 p-4">
        <h3 className="font-bold">{monthly ? "소식 모으기" : "이 주의 소식 찾기"}</h3>
        <div className="flex flex-wrap items-center gap-2">
          <Act why={busy ? BUSY : undecided && "빠진 주를 먼저 정해 주십시오."} variant={looked ? "outline" : "default"} disabled={find.isPending} onClick={() => find.mutate({ do: "find" })}>
            <Search aria-hidden="true" />
            {looked ? "다시 찾기" : monthly ? "주간호 모으기" : "자료 찾기"}
          </Act>
          {monthly && looked && (
            <Button variant="outline" disabled={busy || find.isPending} onClick={() => find.mutate({ do: "find", more: true })}>
              달 전체에서 더 찾기
            </Button>
          )}
        </div>
        <Refused error={find.error} />
        {failed.length > 0 && (
          <Alert variant="warning">
            <AlertDescription>
              <p className="font-semibold">연결하지 못한 자료원이 있습니다. 자료가 없는 것이 아닙니다.</p>
              <ul className="list-disc pl-5">
                {failed.map((f) => (
                  <li key={f}>{f}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        )}
        {issue.lanes.length > 0 && (
          <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]" aria-label="갈래마다의 결과">
            {issue.lanes.map((l) => (
              <React.Fragment key={l.lane}>
                <dt className="font-medium">{labelOf(about.lanes, l.lane)}</dt>
                <dd className="text-muted-foreground">{laneLine(l)}</dd>
              </React.Fragment>
            ))}
          </dl>
        )}
        {off.length > 0 && (
          <p className="text-sm text-muted-foreground">
            지금 쓰지 않는 자료원: <UntrustedText text={off.map((s) => s.label).join(", ")} />
          </p>
        )}
      </Card>
      <EntryForm {...props} />
      <Used issue={issue} busy={busy} />
      <Act why={issue.items.length === 0 && "먼저 자료를 찾거나 직접 넣어 주십시오."} onClick={() => goTo("pick")}>
        다음: {issue.steps.find((s) => s.key === "pick")?.label}
      </Act>
    </div>
  );
}
