/** 과제의 분야(경영/기술) 확인 (ADR 0122) — 앱이 짐작한 값은 제안으로만 보이고, 사용자가 누른 값만 과제에 저장된다.
 *  확인하면 성과 종류를 그 분야의 순서로 보인다. 확인 전에는 기본 순서. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { ProblemBanner } from "@/components/ProblemBanner";
import { saveField, useAfterField, type OutcomesField, type ResearchField } from "./api";

function sentence(field: OutcomesField): string {
  if (field.label) return `과제의 분야: ${field.label} — 이 분야에 맞는 순서로 보입니다.`;
  if (field.guess) return `앱이 짐작한 분야: ${field.guess.label} — 맞습니까? (짐작한 까닭: ${field.guess.why})`;
  return "이 과제의 분야를 고르면 그 분야에 맞는 순서로 보입니다.";
}

export function FieldLine({ projectId, field }: { projectId: string; field: OutcomesField }) {
  const after = useAfterField();
  const textId = React.useId();
  const first = React.useRef<HTMLDivElement>(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const save = async (value: ResearchField | null) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await saveField(projectId, value);
      await after(projectId);
      if (value === null) first.current?.querySelector("button")?.focus(); // [확인 지우기] 는 사라진다
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-2 rounded-lg border px-3 py-2" data-testid="outcomes-field">
      <p id={textId} role="status" className="text-sm">
        {sentence(field)}
      </p>
      <div ref={first} role="group" aria-labelledby={textId} className="flex flex-wrap items-center gap-2">
        {field.options.map((o) => (
          <Button
            key={o.key}
            type="button"
            size="sm"
            variant={field.value === o.key ? "default" : "outline"}
            aria-pressed={field.value === o.key}
            aria-disabled={busy}
            onClick={() => field.value !== o.key && void save(o.key)}
          >
            {o.label}
          </Button>
        ))}
        {field.value && (
          <Button type="button" size="sm" variant="ghost" aria-disabled={busy} onClick={() => void save(null)}>
            확인 지우기
          </Button>
        )}
      </div>
      <ProblemBanner error={error} />
    </div>
  );
}
