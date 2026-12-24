/** "유사과제 연구비 참고" (ADR 0118) — 편집기 표 위의 읽을거리. 누를 때만 찾고, 찾은 결과는 문서에 남는다.
 *  금액 칸을 채우지 않는다(자동 입력 단추 없음 — 금액은 사람이 넣는다). 저장하지 않은 고침은 그대로 둔다. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAiCall } from "@/lib/useAiCall";
import { cn } from "@/lib/utils";
import { budgetKeys, getBudget, type BudgetView } from "./api";
import { findReference, foundOn, mergeReference, type ReferenceValue, type ReferenceView } from "./reference";
import type { BudgetSectionProps } from "./sections";

function detail(v: ReferenceValue): string {
  return [v.kind, v.status, v.budget_text ? `적힌 글: ${v.budget_text}` : ""].filter(Boolean).join(" · ");
}

function Amount({ value }: { value: ReferenceValue }) {
  return <span className={cn("tabular-nums", value.check ? "text-xs font-medium text-destructive" : "font-semibold")}>{value.amount_text}</span>;
}

function Result({ view }: { view: ReferenceView }) {
  return (
    <div className="space-y-3">
      <p className="break-keep text-sm font-semibold" data-testid="reference-headline">
        {view.headline}
      </p>
      {view.notes.length > 0 && (
        <ul className="space-y-0.5 text-xs text-muted-foreground" data-testid="reference-notes">
          {view.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {view.items.length > 0 && (
        <ul className="divide-y rounded-lg border" aria-label="연구비를 참고한 과제" data-testid="reference-items">
          {view.items.map((item, i) => (
            <li key={i} className="space-y-1 p-2.5">
              <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                <p className="min-w-0 flex-1 basis-48 break-words text-sm">
                  {item.title}
                  {item.year !== null && <span className="ml-1 text-xs text-muted-foreground">({item.year}년)</span>}
                </p>
                <Amount value={item} />
              </div>
              <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge variant={item.similar ? "default" : "outline"}>{item.similar_label}</Badge>
                <span className="min-w-0 break-words">{detail(item)}</span>
              </p>
              {(item.others.length > 0 || item.others_hidden > 0) && (
                <ul className="space-y-0.5 border-l pl-2 text-xs text-muted-foreground" aria-label="같은 과제의 다른 값">
                  {item.others.map((o, n) => (
                    <li key={n} className="break-words">
                      {o.year !== null ? `${o.year}년 ` : ""}
                      <Amount value={o} /> — {[o.title !== item.title ? o.title : "", detail(o)].filter(Boolean).join(" · ")}
                    </li>
                  ))}
                  {item.others_hidden > 0 && <li>외 {item.others_hidden}건</li>}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
      <ul className="space-y-0.5 text-xs text-muted-foreground" data-testid="reference-cautions">
        {view.cautions.map((c) => (
          <li key={c}>{c}</li>
        ))}
        {foundOn(view.found_at) && <li>찾은 날짜: {foundOn(view.found_at)} — 그 뒤에 자료가 바뀌었을 수 있습니다.</li>}
      </ul>
    </div>
  );
}

export default function ReferencePanel({ docId, readOnly }: BudgetSectionProps) {
  const qc = useQueryClient();
  // 편집기가 이미 읽은 문서만 본다 — 여기서 다시 읽으면 편집기의 버전만 앞서간다
  const doc = useQuery({ queryKey: budgetKeys.doc(docId), queryFn: () => getBudget(docId), enabled: false });
  const call = useAiCall((_: null, signal) => findReference(docId, signal));
  const view = doc.data?.budget.reference ?? null;
  const find = async () => {
    const out = await call.run(null);
    if (!out?.found) return;
    await qc.cancelQueries({ queryKey: budgetKeys.doc(docId) }); // 먼저 떠난 읽기가 늦게 와서 덮지 않게
    qc.setQueryData<{ budget: BudgetView }>(budgetKeys.doc(docId), (held) => ({ budget: mergeReference(held?.budget, out) }));
  };
  const failed = call.data && !call.data.found && !call.pending ? call.data.message : "";
  return (
    <div className="space-y-3" data-testid="budget-reference">
      <h2 className="text-base font-semibold">유사과제 연구비 참고</h2>
      <p className="text-xs text-muted-foreground">
        유사과제 확인 표에서 유사하다고 고른 과제(고르지 않은 과제는 AI 판정) 가운데 사내 자료에 연구비가 적힌 것을 찾습니다.
      </p>
      {!readOnly && (
        <Button variant="outline" size="sm" disabled={call.pending} onClick={() => void find()}>
          <Search aria-hidden="true" />
          {view ? "다시 찾기" : "유사과제 연구비 찾아보기"}
        </Button>
      )}
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="유사과제 확인" />
      <AiCancelledNote show={call.cancelled} />
      <ProblemBanner error={call.error} />
      {failed && (
        <p role="status" className="text-sm font-medium text-destructive" data-testid="reference-failed">
          {failed}
        </p>
      )}
      {view ? <Result view={view} /> : readOnly && <p className="text-sm text-muted-foreground">유사과제 연구비는 문서를 쓴 사람에게만 보입니다.</p>}
    </div>
  );
}
