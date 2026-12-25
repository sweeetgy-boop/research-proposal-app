/** 예상 성과(안) 한 건 (ADR 0097·0122) — 종류별 후보: 이름(안)·나온 항목과 그 구절·쓸 부서·적용 대상, 특허·논문은
 *  비슷한 기존 건 1~3건·차이점. 처음에는 추천이 있는 종류만 펼치고 나머지는 이름과 "추천 없음" 한 줄로 접는다.
 *  고르기는 확인란(저장은 단추로만), 연구계획서 화면에서는 [기대효과·활용방안에 넣기]. 점수·확률 같은 수치는 없다.
 *  글은 모두 비신뢰 텍스트 — 글자로만 그린다. */
import * as React from "react";
import { ChevronDown, ExternalLink, FilePlus2, Save } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";
import { useToast } from "@/components/ui/toast";
import { planKeys } from "@/features/plans/api";
import { applyToPlan, saveChoices, useAfterOutcomes, type OutcomeBranch, type OutcomeCandidate, type OutcomesView } from "./api";
import { FieldLine } from "./FieldLine";
import { branchState, choiceChanged, chosenOf, isSearched, toggle } from "./model";
import { SAVE_CHOICES_FIRST, SAVE_PLAN_FIRST } from "./suggest";
import { HeldNotice, UtilizationChecks } from "./UtilizationChecks";

export interface PlanTarget {
  planDocId: string;
  planVersion: number;
  /** 계획서 칸에 저장하지 않은 고침이 있다 — 넣으면 [저장] 때 덮이므로 넣지 않는다 */
  dirty?: boolean;
}

function Similar({ c }: { c: OutcomeCandidate }) {
  if (!c.no_similar && c.similar.length === 0) return null; // 특허·논문 밖의 종류 — 기존 건을 찾지 않는다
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

/** 과제의 그 구절·쓸 부서·적용 대상 — 확인된 것만 보인다. 특허·논문 밖의 종류는 부서가 입력에 없으면 빈칸으로 둔다 */
function Facts({ c, blankDepartment }: { c: OutcomeCandidate; blankDepartment: boolean }) {
  const rows = [
    ["과제의 내용", c.quote && `“${c.quote}”`],
    ["쓸 부서", c.department],
    ["적용 대상", c.target],
  ].filter(([name, text]) => text || (blankDepartment && name === "쓸 부서"));
  if (rows.length === 0) return null;
  return (
    <dl className="space-y-1 text-sm">
      {rows.map(([name, text]) => (
        <div key={name} className="flex flex-wrap gap-x-2">
          <dt className="shrink-0 text-muted-foreground">{name}</dt>
          <dd className="min-w-0 break-words">
            {text ? (
              <UntrustedText text={text} />
            ) : (
              <span className="inline-block w-24 border-b border-border">
                <span className="sr-only">비어 있음</span>
              </span>
            )}
          </dd>
        </div>
      ))}
    </dl>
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
  const bodyId = `${titleId}-body`;
  // 추천이 있는 종류만 펼쳐 시작한다 — 사람이 접고 펴면 그대로 둔다
  const [open, setOpen] = React.useState(branch.candidates.length > 0);
  return (
    <section aria-labelledby={titleId} className="space-y-2" data-testid={`outcomes-${branch.key}`}>
      <h3 id={titleId} className="text-base font-semibold">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen(!open)}
          className="flex min-h-10 w-full items-center gap-2 rounded-md text-left hover:bg-muted/60"
        >
          <ChevronDown className={cn("size-4 shrink-0 transition-transform motion-reduce:transition-none", !open && "-rotate-90")} aria-hidden="true" />
          <span className="min-w-0 break-words">
            {branch.label} — {branch.candidates.length > 0 && "예상 성과(안) "}
            <span className="text-sm font-normal text-muted-foreground tabular-nums">{branchState(branch)}</span>
          </span>
        </button>
      </h3>
      <div id={bodyId} hidden={!open} className="space-y-2">
      {branch.rule && <p className="break-words text-xs text-muted-foreground">근거: {branch.rule}</p>}
      {branch.notice && <p className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">{branch.notice}</p>}
      {branch.failed && branch.candidates.length === 0 && (
        <p className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">AI의 답을 받지 못했습니다. 다시 받으면 새로 찾습니다.</p>
      )}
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
              <Facts c={c} blankDepartment={!isSearched(branch.key)} />
              <Similar c={c} />
            </li>
          );
        })}
      </ul>
      </div>
    </section>
  );
}

export function OutcomesCard({
  view,
  planTarget,
  runId,
  hint,
  onApplied,
}: {
  view: OutcomesView;
  /** 있으면 [기대효과·활용방안에 넣기] 를 보인다 */
  planTarget?: PlanTarget | null;
  /** 있으면 그 제안서의 체크 제안과 [제안서 …에 넣기] 를 보인다 */
  runId?: string | null;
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
  const [held, setHeld] = React.useState<string | null>(null);
  React.useEffect(() => {
    setLocal(null);
    setHeld(null);
  }, [view.doc_id]);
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
  const onApply = async (again = false) => {
    if (!planTarget || planTarget.dirty) return;
    setBusy("apply");
    setError(null);
    try {
      const current = changed ? await save() : view;
      if (!current) return;
      const out = await applyToPlan(current.doc_id, planTarget.planDocId, planTarget.planVersion, again);
      setHeld(out.held_notice ?? null);
      after(out.outcomes);
      void qc.invalidateQueries({ queryKey: planKeys.doc(planTarget.planDocId) });
      if (out.added > 0) toast("고른 예상 성과(안)를 기대효과·활용방안 칸에 넣었습니다.", "success");
      else if (!out.held_notice) toast("이미 넣은 내용입니다.", "success");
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
        {view.source.label}에서 받음{view.source.title ? ` (${view.source.title})` : ""}
        {!view.shared && ` · ${view.search.live_label} · 찾은 기존 건 ${view.search.found.map((f) => `${f.label} ${f.count}건`).join(", ")}`}
      </p>
      {view.ai.notice && (
        <p role="status" className="rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="outcomes-ai-failed">
          {view.ai.notice}
        </p>
      )}
      {view.others_notice && <p className="text-sm text-muted-foreground">{view.others_notice}</p>}
      {view.field && view.project_id && <FieldLine projectId={view.project_id} field={view.field} />}
      {view.shared && total === 0 && (
        <p className="text-sm text-muted-foreground" data-testid="shared-none">
          고른 성과 없음
        </p>
      )}
      {view.branches.map((b) => (
        <BranchList key={`${view.doc_id}-${b.key}`} branch={b} chosen={chosen} editable={view.editable} onToggle={(id) => setLocal(toggle(chosen, id))} />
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
      {view.editable && planTarget && held && <HeldNotice text={held} disabled={busy !== null || !!planTarget.dirty} onAgain={() => void onApply(true)} />}
      {view.editable && total > 0 && planTarget?.dirty && (
        <p role="status" className="rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="outcomes-save-plan-first">
          {SAVE_PLAN_FIRST}
        </p>
      )}
      {view.editable && total > 0 && !planTarget && hint && <p className="text-xs text-muted-foreground">{hint}</p>}
      {view.editable && total > 0 && runId && (
        <UtilizationChecks docId={view.doc_id} target={{ run_id: runId }} hold={changed ? SAVE_CHOICES_FIRST : null} body />
      )}
      {view.editable && total > 0 && planTarget && (
        <UtilizationChecks
          docId={view.doc_id}
          target={{ plan_doc_id: planTarget.planDocId, base_version: planTarget.planVersion }}
          hold={changed ? SAVE_CHOICES_FIRST : planTarget.dirty ? SAVE_PLAN_FIRST : null}
        />
      )}
    </div>
  );
}
