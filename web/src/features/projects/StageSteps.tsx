/** 과제 단계 표시 — 제안 → 검토 → 계획 → 수행 → 완료. 지금 단계는 `aria-current="step"`. */
import { Check } from "lucide-react";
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
              s.state === "done" && "border-transparent bg-mint text-mint-foreground",
              s.state === "todo" && "bg-card text-muted-foreground",
            )}
          >
            {s.state === "done" ? (
              <Check className="size-4" aria-hidden="true" />
            ) : (
              <span aria-hidden="true" className="tabular-nums">
                {i + 1}
              </span>
            )}
            <span>{s.label}</span>
            <span className="sr-only">{s.state === "done" ? " (지남)" : s.state === "current" ? " (지금 단계)" : " (남음)"}</span>
          </li>
        ))}
      </ol>
      <ProgressBar value={stagePercent(steps)} label={label} showValue={false} />
    </div>
  );
}
