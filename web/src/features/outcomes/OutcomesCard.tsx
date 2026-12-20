/** 예상 성과(안) 한 건 (ADR 0097) — 갈래(특허·논문)별 후보: 제목(안)·나온 항목·비슷한 기존 특허·논문 1~3건·차이점.
 *  고르기는 확인란(저장은 단추로만), 연구계획서 화면에서는 [기대효과·활용방안에 넣기]. 점수·확률 같은 수치는 없다.
 *  글은 모두 비신뢰 텍스트 — 글자로만 그린다. */
import * as React from "react";
import { ExternalLink, FilePlus2, Save } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { useToast } from "@/components/ui/toast";
import { planKeys } from "@/features/plans/api";
import { applyToPlan, saveChoices, useAfterOutcomes, type OutcomeBranch, type OutcomeCandidate, type OutcomesView } from "./api";
import { choiceChanged, chosenOf, toggle } from "./model";
import { SAVE_PLAN_FIRST } from "./suggest";

export interface PlanTarget {
  planDocId: string;
  planVersion: number;
  /** 계획서 칸에 저장하지 않은 고침이 있다 — 넣으면 [저장] 때 덮이므로 넣지 않는다 */
  dirty?: boolean;
}

function Similar({ c }: { c: OutcomeCandidate }) {
  if (c.no_similar) {
    return (
      <p className="text-sm text-muted-foreground" data-testid="no-similar">
        비슷한 기존 건: {c.difference}
      </p>
    );
  }
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">비슷한 기존 건</p>
      <ul className="space-y-1" aria-label={`${c.title} 와 비슷한 기존 건`}>
        {c.similar.map((s) => (
          <li key={s.ref} className="flex flex-wrap items-baseline gap-x-2 break-words">
            <UntrustedText text={s.title} />
            <span className="text-xs text-muted-foreground">
              {[s.source_label, s.by, s.year ? `${s.year}년` : ""].filter(Boolean).join(" · ")}
            </span>
            {s.url && (
              <a href={s.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-xs underline-offset-4 hover:underline">
                원문
                <ExternalLink className="size-3" aria-hidden="true" />
              </a>
            )}
          </li>
        ))}
      </ul>
      <p className="font-medium">차이점</p>
      <UntrustedText as="p" text={c.difference} className="text-sm" />
    </div>
  );
}

function BranchList({
  branch,
  chosen,
  editable,
  onToggle,
}: {
  branch: OutcomeBranch;
  chosen: string[];
  editable: boolean;
  onToggle: (id: string) => void;
}) {
  const titleId = React.useId();
  return (
    <section aria-labelledby={titleId} className="space-y-2" data-testid={`outcomes-${branch.key}`}>
      <h3 id={titleId} className="text-base font-semibold">
        {branch.label} — 예상 성과(안) <span className="text-sm font-normal text-muted-foreground tabular-nums">{branch.candidates.length}건</span>
      </h3>
      {branch.notice && <p className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">{branch.notice}</p>}
      <ul className="space-y-2" aria-label={`${branch.label} 예상 성과(안) 목록`}>
        {branch.candidates.map((c) => {
          const box = `outcome-${c.id}-${titleId}`;
          return (
            <li key={c.id} className="space-y-2 rounded-lg border p-3" data-testid="outcome-row">
              <div className="flex items-start gap-2">
                {editable && <Checkbox id={box} checked={chosen.includes(c.id)} onChange={() => onToggle(c.id)} className="mt-0.5" />}
                <label htmlFor={editable ? box : undefined} className="min-w-0 flex-1 space-y-1">
                  <UntrustedText as="p" text={`${branch.label} 「${c.title}」`} className="break-words font-medium" />
                  <span className="block text-xs text-muted-foreground">나온 곳: {c.basis.map((b) => b.title).join(", ")}</span>
                </label>
              </div>
              <Similar c={c} />
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function OutcomesCard({
  view,
  planTarget,
  hint,
  onApplied,
}: {
  view: OutcomesView;
  /** 있으면 [기대효과·활용방안에 넣기] 를 보인다 */
  planTarget?: PlanTarget | null;
  /** 넣을 연구계획서가 없을 때의 안내 */
  hint?: string;
  onApplied?: (added: number) => void;
}) {
  const after = useAfterOutcomes();
  const qc = useQueryClient();
  const { toast } = useToast();
  const [local, setLocal] = React.useState<string[] | null>(null);
  const [busy, setBusy] = React.useState<"save" | "apply" | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  React.useEffect(() => setLocal(null), [view.doc_id]);
  const chosen = chosenOf(view, local);
  const changed = choiceChanged(view, local);
  const total = view.branches.reduce((n, b) => n + b.candidates.length, 0);

  const save = async (): Promise<OutcomesView | null> => {
    const out = await saveChoices(view.doc_id, view.version, chosen);
    after(out.outcomes);
    setLocal(null);
    return out.outcomes;
  };
  const onSave = async () => {
    setBusy("save");
    setError(null);
    try {
      await save();
      toast("고른 예상 성과(안)를 저장했습니다.", "success");
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };
  const onApply = async () => {
    if (!planTarget || planTarget.dirty) return;
    setBusy("apply");
    setError(null);
    try {
      const current = changed ? await save() : view;
      if (!current) return;
      const out = await applyToPlan(current.doc_id, planTarget.planDocId, planTarget.planVersion);
      after(out.outcomes);
      void qc.invalidateQueries({ queryKey: planKeys.doc(planTarget.planDocId) });
      toast(out.added > 0 ? "고른 예상 성과(안)를 기대효과·활용방안 칸에 넣었습니다." : "이미 넣은 내용입니다.", "success");
      onApplied?.(out.added);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="space-y-3" data-testid="outcomes-card">
      <p className="text-sm text-muted-foreground">{view.notice}</p>
      <p className="text-xs text-muted-foreground">
        {view.source.label}에서 받음{view.source.title ? ` (${view.source.title})` : ""} · {view.search.live_label} · 찾은 기존 건 {view.search.found.map((f) => `${f.label} ${f.count}건`).join(", ")}
      </p>
      {view.ai.notice && (
        <p role="status" className="rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="outcomes-ai-failed">
          {view.ai.notice}
        </p>
      )}
      {view.branches.map((b) => (
        <BranchList key={b.key} branch={b} chosen={chosen} editable={view.editable && view.ai.ok} onToggle={(id) => setLocal(toggle(chosen, id))} />
      ))}
      {view.dropped_notice && <p className="text-xs text-muted-foreground">{view.dropped_notice}</p>}
      <ProblemBanner error={error} />
      {view.editable && total > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" disabled={!changed || busy !== null} onClick={() => void onSave()}>
            <Save aria-hidden="true" />
            {busy === "save" ? "저장하는 중…" : "고른 것 저장"}
          </Button>
          {planTarget && (
            <Button type="button" disabled={chosen.length === 0 || busy !== null || !!planTarget.dirty} onClick={() => void onApply()}>
              <FilePlus2 aria-hidden="true" />
              {busy === "apply" ? "넣는 중…" : "기대효과·활용방안에 넣기"}
            </Button>
          )}
          <span className="text-xs text-muted-foreground tabular-nums">고른 것 {chosen.length}건</span>
        </div>
      )}
      {view.editable && total > 0 && planTarget?.dirty && (
        <p role="status" className="rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="outcomes-save-plan-first">
          {SAVE_PLAN_FIRST}
        </p>
      )}
      {view.editable && total > 0 && !planTarget && hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
