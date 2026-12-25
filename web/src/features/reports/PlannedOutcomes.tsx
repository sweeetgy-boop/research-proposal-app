/** 보고서 패널의 "계획했던 성과" (ADR 0124) — 예상 성과(안)에서 고른 것의 읽기 전용 참고.
 *  넣는 단추가 없다: 실제 실적은 사용자가 보고서 칸에 직접 적는다. 고른 것이 없으면 구획도 없다. 글은 글자로만 그린다. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import type { PlannedGroup, PlannedItem, usePlanned } from "./planned";

export const PLAN_ONLY = "계획일 뿐 실적이 아닙니다 — 실제 실적은 직접 적어 주십시오.";

export function PlannedOutcomes({ planned }: { planned: ReturnType<typeof usePlanned> }) {
  const id = React.useId();
  if (planned.failed) {
    return (
      <div role="status" className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground" data-testid="planned-failed">
        <span>계획했던 성과를 불러오지 못했습니다.</span>
        <Button type="button" variant="outline" size="sm" onClick={planned.retry}>
          다시 불러오기
        </Button>
      </div>
    );
  }
  const broken = planned.unreadable > 0 && (
    <p className="text-xs text-muted-foreground" data-testid="planned-unreadable">
      읽지 못한 예상 성과(안) 문서 {planned.unreadable}건에서 고른 것은 빠져 있습니다.
    </p>
  );
  if (planned.groups.length === 0) return broken || null;
  return (
    <section aria-labelledby={id} data-testid="planned-outcomes" className="space-y-2 rounded-lg bg-muted/50 p-3">
      <div>
        <h3 id={id} className="text-sm font-semibold">
          계획했던 성과
        </h3>
        <p className="mt-0.5 text-xs text-muted-foreground">예상 성과(안)에서 고른 것입니다. {PLAN_ONLY}</p>
      </div>
      <dl className="space-y-2">
        {planned.groups.map((g: PlannedGroup) => (
          <div key={g.key}>
            <dt className="text-xs font-medium">{g.label}</dt>
            <dd>
              <ul className="mt-0.5 list-disc space-y-0.5 pl-5 text-sm">
                {g.items.map((it) => (
                  <li key={`${it.kind_label}-${it.title}`} className="break-words">
                    {it.title} <span className="text-xs text-muted-foreground">({it.kind_label})</span>
                  </li>
                ))}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
      {planned.locked > 0 && <p className="text-xs text-muted-foreground">잠긴 예상 성과(안) 문서 {planned.locked}건에서 고른 것은 빠져 있습니다.</p>}
      {broken}
    </section>
  );
}

/** 고치는 화면의 그 칸 제목 아래에 붙는 참고 한 줄 */
export function PlannedHint({ id, items }: { id: string; items: PlannedItem[] | undefined }) {
  if (!items?.length) return null;
  return (
    <p id={id} className="break-words text-xs text-muted-foreground" data-testid="planned-hint">
      계획했던 성과(실적 아님): {items.map((it) => `${it.title} (${it.kind_label})`).join(" · ")}
    </p>
  );
}
