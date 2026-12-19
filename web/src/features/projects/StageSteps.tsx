/** 과제 단계 표시 — 제안 → 검토 → 계획 → 수행 → 완료. 지금 단계만 강조한다(`aria-current="step"`).
 *  지나온 단계에는 완료 표시(✓)를 붙이지 않는다 — 착수일만 넣어도 "수행"이 되므로, 하지 않은 검토·계획이
 *  끝난 것처럼 읽히면 안 된다. 지나온 단계는 흐리게만 보인다. */
import type { StageStep } from "@/app/feature";
import { ProgressBar } from "@/components/ui/progress-bar";
import { cn } from "@/lib/utils";
import { stagePercent } from "./model";

export function StageSteps({ steps, label }: { steps: readonly StageStep[]; label: string }) {
  if (steps.length === 0) return null;
  return (
    <div className="space-y-3">
      <ol className="flex flex-wrap gap-x-2 gap-y-2" aria-label={label}>
        {steps.map((s, i) => (
          <li
            key={s.key}
            aria-current={s.state === "current" ? "step" : undefined}
            data-state={s.state}
            className={cn(
              "inline-flex min-h-9 items-center gap-1.5 rounded-full border px-3 text-sm",
              s.state === "current" && "border-primary bg-primary text-primary-foreground font-semibold",
              s.state === "past" && "border-transparent bg-muted text-muted-foreground",
              s.state === "todo" && "bg-card text-muted-foreground",
            )}
          >
            <span aria-hidden="true" className="tabular-nums">
              {i + 1}
            </span>
            <span>{s.label}</span>
            {s.state === "current" && <span className="sr-only"> (지금 단계)</span>}
          </li>
        ))}
      </ol>
      <ProgressBar value={stagePercent(steps)} label={label} showValue={false} />
    </div>
  );
}
