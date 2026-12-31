/** AI 가 낸 의미와 제안을 종이의 차례대로 하나씩 읽고 확인한다. 한꺼번에 확인하는 단추는 두지 않는다. */
import * as React from "react";
import { Check, ChevronLeft, ChevronRight } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { Content, MakeIssue, Problem, Sentence } from "./api";
import { Origins } from "./Compare";
import { toConfirm } from "./model";
import { Here } from "./here";
import { Confirm } from "./slots";

const Read = ({ rows }: { rows: Sentence[] }) => rows.filter((s) => s.text).map((s, i) => <UntrustedText key={i} as="p" className="break-words leading-relaxed" text={s.text} />);

export function Meanings({ issue, content, busy, dirty, goToProblem }: { issue: MakeIssue; content: Content; busy: boolean; dirty: boolean; goToProblem: (p: Pick<Problem, "slot" | "code">) => void }) {
  const rows = toConfirm(content);
  const [at, setAt] = React.useState(() => rows.find((r) => !r.checked)?.slot ?? "");
  const title = React.useRef<HTMLHeadingElement>(null);
  const here = React.useMemo(() => ({ issue, busy, dirty }), [issue, busy, dirty]);
  if (!rows.length) return null;
  const n = Math.max(0, rows.findIndex((r) => r.slot === at));
  const row = rows[n]!;
  const name = (slot: string) => issue.slots[slot] ?? "새로 더한 칸";
  const go = (slot: string) => {
    setAt(slot);
    requestAnimationFrame(() => title.current?.focus());
  };
  const used = new Set([...row.sentences, ...row.about].flatMap((s) => s.sources));
  const about = row.about.some((s) => s.text);
  return (
    <Card role="region" aria-label="의미와 제안 확인" className="space-y-3 p-4 text-sm">
      <div>
        <h3 className="text-base font-bold">의미와 제안을 하나씩 확인하기</h3>
        <p role="status" className="text-muted-foreground">
          {rows.length}개 가운데 {rows.filter((r) => r.checked).length}개를 확인했습니다.
        </p>
      </div>
      <ol className="flex flex-wrap gap-1.5" aria-label="확인할 차례">
        {rows.map((r, i) => (
          <li key={r.slot}>
            <button
              type="button"
              aria-current={i === n ? "step" : undefined}
              aria-label={`${name(r.slot)} — ${r.checked ? "확인함" : "확인 전"}`}
              onClick={() => go(r.slot)}
              className={cn("inline-flex size-9 items-center justify-center rounded-full border font-medium", i === n ? "border-primary bg-primary text-primary-foreground" : r.checked ? "border-transparent bg-mint text-mint-foreground" : "bg-card")}
            >
              {r.checked ? <Check className="size-4" aria-hidden="true" /> : i + 1}
            </button>
          </li>
        ))}
      </ol>
      <div className="space-y-3 rounded-md border p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 ref={title} tabIndex={-1} className="font-semibold outline-none">
            {name(row.slot)}
          </h4>
          <Button size="sm" variant="outline" aria-label={`고치러 가기 — ${name(row.slot)}`} onClick={() => goToProblem({ slot: row.slot, code: "" })}>
            고치러 가기
          </Button>
        </div>
        <div className="space-y-1.5 text-base">
          {row.heading && <UntrustedText as="p" className="font-bold" text={row.heading} />}
          <Read rows={row.sentences} />
          {row.notes.map(
            (x) =>
              x.text && (
                <p key={x.name} className="break-words">
                  <span className="font-medium">{x.name}</span> <UntrustedText text={x.text} />
                </p>
              ),
          )}
        </div>
        {about && (
          <details>
            <summary className="min-h-8 cursor-pointer font-medium">함께 실린 소식 보기</summary>
            <div className="space-y-1 pt-1 text-muted-foreground">
              <Read rows={row.about} />
            </div>
          </details>
        )}
        <Origins items={[...issue.items, ...issue.studies].filter((i) => used.has(i.id))} />
        <Here.Provider value={here}>
          <Confirm key={row.slot} slot={row.slot} checked={row.checked} />
        </Here.Provider>
      </div>
      <div className="flex justify-between gap-2">
        <Button variant="outline" disabled={n === 0} onClick={() => go(rows[n - 1]!.slot)}>
          <ChevronLeft aria-hidden="true" />
          이전
        </Button>
        <Button variant="outline" disabled={n === rows.length - 1} onClick={() => go(rows[n + 1]!.slot)}>
          다음
          <ChevronRight aria-hidden="true" />
        </Button>
      </div>
    </Card>
  );
}
