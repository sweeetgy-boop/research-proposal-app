/** 고치는 화면이 함께 쓰는 틀 — 접는 칸, 묶음, AI 제안의 확인, 소식 칸들 */
import * as React from "react";
import { Trash2 } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { useProposal, type Item, type NewsRow } from "./api";
import { One, Sentences } from "./Fields";
import { Here, swap, type SetList } from "./here";
import { newNews, slotId } from "./model";
import { Refused } from "./Unsaved";

/** 접는 칸 하나 = 종이의 자리 하나. 이름과 문제는 서버의 것 */
export function Slot({ slot, name, also = [], children }: { slot: string; name?: string; /** 이 칸에서 함께 고치는 자리 */ also?: string[]; children: React.ReactNode }) {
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
export function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="space-y-2">
      <h3 className="font-bold">{title}</h3>
      {children}
    </section>
  );
}

/** AI 제안 — 담당자가 읽고 확인해야 확정된다 */
export function Confirm({ slot, checked }: { slot: string; checked: boolean }) {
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
        {dirty ? "고친 글을 저장하면 누를 수 있습니다." : "글을 고치면 확인이 풀립니다."}
      </p>
      <Refused error={put.error} />
    </div>
  );
}

/** 소식 칸들 — 옛 모양의 '분야별 소식'과 분야 쪽의 '그 밖의 소식'이 함께 쓴다 */
export function NewsSlots({ rows, items, set, slotOf, label = "소식 더하기", more = true, all = rows }: { rows: NewsRow[]; /** 더할 수 있는 소식 */ items: Item[]; set: SetList<NewsRow>; slotOf: (id: string) => string; label?: string; more?: boolean; /** 번호가 겹치지 않게 볼 줄들 */ all?: NewsRow[] }) {
  const { busy } = React.useContext(Here)!;
  const id = React.useId();
  return (
    <>
      {rows.map((r) => {
        const put = (next: Partial<NewsRow>) => set(swap(r.id, { ...r, ...next }));
        return (
          <Slot key={r.id} slot={slotOf(r.id)}>
            <One label="제목" value={r.title} onChange={(title) => put({ title })} />
            <Sentences label="글" value={r.body} onChange={(body) => put({ body })} />
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => set((old) => old.filter((x) => x.id !== r.id))}>
              <Trash2 aria-hidden="true" />이 소식 빼기
            </Button>
          </Slot>
        );
      })}
      {more && items.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Label htmlFor={id}>{label}</Label>
          <Select
            id={id}
            className="w-full sm:w-80"
            value=""
            disabled={busy}
            onChange={(e) => {
              const item = items.find((i) => i.id === e.target.value);
              if (item) set((old) => [...old, newNews(all, item)]);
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
    </>
  );
}
