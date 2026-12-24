/** "AI 품목·산출근거 제안" (ADR 0119) — 저장하지 않는다. [넣기]를 누른 것만 편집기의 줄이 되고(수량·단가·금액은 빈칸)
 *  [저장] 때 저장된다. 사람이 이미 적은 산출근거는 덮지 않는다. */
import * as React from "react";
import { Plus, Sparkles } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { useAiCall } from "@/lib/useAiCall";
import type { BudgetInput } from "./api";
import type { BudgetSectionProps } from "./sections";
import { applySuggestion, suggestItems, suggestState, type SuggestState, type Suggestion } from "./suggestApi";

const FILL_YOURSELF = "AI 제안 — 금액·수량은 직접 넣어 주십시오";
const STATE_TEXT: Record<Exclude<SuggestState, "open">, string> = {
  present: "이미 적혀 있습니다",
  taken: "이미 적은 산출근거가 있어 넣지 않습니다 — 문구만 참고하십시오",
  none: "'해당 없음'을 고른 비목입니다",
  full: "줄 수 상한에 닿아 더 넣을 수 없습니다",
};

export default function SuggestPanel({ docId, config, input, readOnly, onChange }: BudgetSectionProps) {
  const ai = useAiCall((budget: BudgetInput, signal: AbortSignal) => suggestItems(docId, budget, signal));
  const [added, setAdded] = React.useState<string[]>([]);
  const answer = ai.data;
  const groups = new Map<string, Suggestion[]>();
  for (const s of answer?.suggestions ?? []) groups.set(s.category_name, [...(groups.get(s.category_name) ?? []), s]);

  const ask = async () => {
    if (await ai.run(input)) setAdded([]);
  };

  return (
    <div className="space-y-3" data-testid="budget-suggest">
      <h2 className="text-base font-semibold">AI 품목·산출근거 제안</h2>
      <p className="text-xs text-muted-foreground">
        제안서 글을 읽고 필요해 보이는 품목과 산출근거 문구만 제안합니다. 금액·단가·수량은 제안하지 않습니다 — 직접 넣어 주십시오. [넣기]를 누른 것만 위의 표에 들어가고 [저장]해야 남습니다. 인건비는 제안하지 않습니다.
      </p>
      {readOnly || config.suggest === false ? (
        <p className="text-sm text-muted-foreground">{readOnly ? "볼 수만 있는 문서라 제안을 받을 수 없습니다." : "지금은 AI 제안을 쓰지 않습니다. 직접 적어 주십시오."}</p>
      ) : (
        <>
          <Button type="button" variant="outline" disabled={ai.pending} onClick={() => void ask()}>
            <Sparkles aria-hidden="true" />
            {answer ? "AI 제안 다시 받기" : "AI 제안 받기"}
          </Button>
          <AiWaiting pending={ai.pending} elapsed={ai.elapsed} onCancel={ai.cancel} what="AI 제안" />
          <AiCancelledNote show={ai.cancelled} />
          <ProblemBanner error={ai.error} />
          {answer && !ai.pending && (
            <div className="space-y-3" data-testid="suggest-result">
              {answer.notice && (
                <p role="status" className="text-sm">
                  {answer.notice}
                </p>
              )}
              {[...groups].map(([name, list]) => (
                <section key={name} aria-label={`${name} 제안`} className="space-y-2">
                  <h3 className="text-sm font-semibold">{name}</h3>
                  <ul className="space-y-2">
                    {list.map((s) => {
                      const state = suggestState(input, config, s);
                      const mine = state === "present" && added.includes(s.id);
                      return (
                        <li key={s.id} className="flex flex-col gap-2 rounded-lg border p-2.5 sm:flex-row sm:items-start sm:justify-between" data-testid={`suggest-${s.id}`}>
                          <div className="min-w-0 space-y-0.5">
                            {s.name !== s.category_name && <p className="break-words text-sm font-medium">{s.name}</p>}
                            <p className="break-words text-sm">{s.basis}</p>
                            <p className="text-xs text-muted-foreground">근거: {s.evidence.map((e) => e.title).join(", ")} 항목</p>
                            {state !== "open" && <p className="text-xs font-medium text-muted-foreground">{mine ? `넣었습니다 (${FILL_YOURSELF})` : STATE_TEXT[state]}</p>}
                          </div>
                          {state === "open" && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="shrink-0 self-start"
                              aria-label={`${s.name} 넣기 — ${s.basis}`}
                              onClick={() => {
                                setAdded((ids) => [...ids, s.id]);
                                onChange(applySuggestion(input, config, s));
                              }}
                            >
                              <Plus aria-hidden="true" />
                              넣기
                            </Button>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ))}
              {answer.dropped_notices.length > 0 && (
                <ul className="space-y-0.5 text-xs text-muted-foreground" data-testid="suggest-dropped">
                  {answer.dropped_notices.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
