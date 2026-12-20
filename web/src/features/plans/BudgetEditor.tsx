/** 연구개발비 표 (ADR 0095) — 사람이 넣는 입력. 계산은 서버 도메인 규칙이 한다(`POST /v1/plans/{id}/budget`,
 *  저장하지 않음). 칸을 벗어날 때(blur)·[합계 계산] 때 계산하고, 치는 동안에는 계산·저장하지 않는다.
 *  빈 칸은 모르는 값 — 합계도 빈칸이다. 없는 비목은 '해당 없음'을 고른다(0). */
import * as React from "react";
import { Calculator, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";
import type { AmountRow, BudgetInput, BudgetResult, LaborRow } from "./api";
import { ACTIVITY_ROWS, money, NONE_LABELS } from "./model";
import { card, td, th } from "./parts";

type ListKey = "external" | "equipment" | "commissioned" | "indirect";
const LISTS: { key: ListKey; title: string; name: string; nameLabel: string; amount: string }[] = [
  { key: "external", title: "외부인건비", name: "name", nameLabel: "구분·성명", amount: "amount" },
  { key: "equipment", title: "연구시설·장비·재료비", name: "item", nameLabel: "품명", amount: "amount" },
  { key: "commissioned", title: "위탁연구비", name: "task", nameLabel: "과업명", amount: "total" },
  { key: "indirect", title: "과학문화활동비", name: "item", nameLabel: "내역", amount: "amount" },
];

export function BudgetEditor({
  value,
  onChange,
  result,
  onCompute,
  computing,
  error,
}: {
  value: BudgetInput;
  onChange: (next: BudgetInput) => void;
  result: BudgetResult | null;
  onCompute: () => void;
  computing: boolean;
  error: unknown;
}) {
  const setLabor = (i: number, patch: Partial<LaborRow>) =>
    onChange({ ...value, internal: value.internal.map((r, n) => (n === i ? { ...r, ...patch } : r)) });
  const setList = (key: ListKey, i: number, patch: AmountRow) =>
    onChange({ ...value, [key]: value[key].map((r, n) => (n === i ? { ...r, ...patch } : r)) });
  const toggleNone = (key: string, on: boolean) =>
    onChange({ ...value, none: on ? [...new Set([...value.none, key])] : value.none.filter((k) => k !== key) });
  const onBlur = (e: React.FocusEvent<HTMLElement>) => {
    if (e.target instanceof HTMLInputElement) onCompute();
  };
  const lines = result?.lines ?? [];
  return (
    <section aria-labelledby="plan-budget-title" className={cn(card, "space-y-4")} data-testid="plan-budget" onBlur={onBlur}>
      <div className="space-y-1">
        <h2 id="plan-budget-title" className="text-base font-semibold">7. 연구개발비 (금액단위: 천원)</h2>
        <p className="text-xs text-muted-foreground">
          내부인건비 = 대표호봉(월) × 연구기간 × 참여율(천원 미만 버림), 과학문화활동비는 인건비의 5% 이하. 빈 칸은 모르는 값이라
          합계도 비워 둡니다. 없는 비목은 '해당 없음'을 고르십시오. [저장]을 눌러야 계획서에 들어갑니다.
        </p>
        {result?.proposal_budget && (
          <p className="text-xs text-muted-foreground" data-testid="proposal-budget">
            참고: 제안서 소요예산(추정액) {result.proposal_budget} — 총괄표에 넣지 않습니다.
          </p>
        )}
      </div>

      <div className="max-w-xs space-y-1.5">
        <Label htmlFor="budget-months">당해연도 연구기간(개월)</Label>
        <Input
          id="budget-months"
          inputMode="numeric"
          value={value.months}
          placeholder={result?.months_source === "project" && result.months ? `${result.months} (과제 날짜)` : ""}
          onChange={(e) => onChange({ ...value, months: e.target.value })}
        />
        {result?.year_note && (
          <p className="text-xs text-muted-foreground" data-testid="budget-year-note">
            금액은 {result.year_note}입니다 — 총괄표 첫 해 열과 당해연도 칸에 들어갑니다.
          </p>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">내부인건비(미지급)</legend>
        {value.internal.map((row, i) => (
          <div key={i} className="grid grid-cols-2 gap-2 rounded-lg border p-2 sm:grid-cols-[1fr_1fr_1fr_1fr_auto_auto]">
            <Input aria-label={`내부인건비 ${i + 1} 구분`} placeholder="구분" value={row.kind ?? ""} onChange={(e) => setLabor(i, { kind: e.target.value })} />
            <Input aria-label={`내부인건비 ${i + 1} 직급`} placeholder="직급" value={row.rank ?? ""} onChange={(e) => setLabor(i, { rank: e.target.value })} />
            <Input aria-label={`내부인건비 ${i + 1} 대표호봉(월)`} placeholder="대표호봉(월)" inputMode="decimal" value={row.base ?? ""} onChange={(e) => setLabor(i, { base: e.target.value })} />
            <Input aria-label={`내부인건비 ${i + 1} 참여율(%)`} placeholder="참여율(%)" inputMode="decimal" value={row.rate ?? ""} onChange={(e) => setLabor(i, { rate: e.target.value })} />
            <span className="self-center text-sm tabular-nums" data-testid={`internal-amount-${i}`}>
              {money(result?.internal_amounts[i])}
            </span>
            <Button type="button" variant="ghost" size="icon" aria-label={`내부인건비 ${i + 1} 줄 지우기`} onClick={() => onChange({ ...value, internal: value.internal.filter((_, n) => n !== i) })}>
              <Trash2 aria-hidden="true" />
            </Button>
          </div>
        ))}
        <div className="flex flex-wrap items-center gap-3">
          <Button type="button" variant="outline" size="sm" onClick={() => onChange({ ...value, internal: [...value.internal, {}] })}>
            <Plus aria-hidden="true" />
            내부인건비 줄 더하기
          </Button>
          <label className="inline-flex min-h-10 items-center gap-2 text-sm">
            <Checkbox checked={value.none.includes("internal")} onChange={(e) => toggleNone("internal", e.target.checked)} />
            내부인건비 해당 없음
          </label>
        </div>
      </fieldset>

      {LISTS.map((list) => (
        <fieldset key={list.key} className="space-y-2">
          <legend className="text-sm font-semibold">{list.title}</legend>
          {value[list.key].map((row, i) => (
            <div key={i} className="grid grid-cols-[1fr_8rem_auto] gap-2">
              <Input aria-label={`${list.title} ${i + 1} ${list.nameLabel}`} placeholder={list.nameLabel} value={row[list.name] ?? ""} onChange={(e) => setList(list.key, i, { [list.name]: e.target.value })} />
              <Input aria-label={`${list.title} ${i + 1} 금액`} placeholder="금액" inputMode="numeric" value={row[list.amount] ?? ""} onChange={(e) => setList(list.key, i, { [list.amount]: e.target.value })} />
              <Button type="button" variant="ghost" size="icon" aria-label={`${list.title} ${i + 1} 줄 지우기`} onClick={() => onChange({ ...value, [list.key]: value[list.key].filter((_, n) => n !== i) })}>
                <Trash2 aria-hidden="true" />
              </Button>
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-3">
            <Button type="button" variant="outline" size="sm" onClick={() => onChange({ ...value, [list.key]: [...value[list.key], {}] })}>
              <Plus aria-hidden="true" />
              줄 더하기
            </Button>
            <label className="inline-flex min-h-10 items-center gap-2 text-sm">
              <Checkbox checked={value.none.includes(list.key)} onChange={(e) => toggleNone(list.key, e.target.checked)} />
              {NONE_LABELS[list.key]} 해당 없음
            </label>
          </div>
        </fieldset>
      ))}

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">연구활동비</legend>
        {ACTIVITY_ROWS.map((r) => {
          const row = value.activity[r.key] ?? {};
          const set = (patch: Record<string, string>) =>
            onChange({ ...value, activity: { ...value.activity, [r.key]: { ...row, ...patch } } });
          return (
            <div key={r.key} className="grid grid-cols-[6rem_1fr_8rem] items-center gap-2">
              <span className="text-sm">{r.title}</span>
              <Input aria-label={`${r.title} 산출근거`} placeholder="산출근거" value={row.basis ?? ""} onChange={(e) => set({ basis: e.target.value })} />
              <Input aria-label={`${r.title} 금액`} placeholder="금액" inputMode="numeric" value={row.amount ?? ""} onChange={(e) => set({ amount: e.target.value })} />
            </div>
          );
        })}
        <label className="inline-flex min-h-10 items-center gap-2 text-sm">
          <Checkbox checked={value.none.includes("activity")} onChange={(e) => toggleNone("activity", e.target.checked)} />
          연구활동비 해당 없음
        </label>
      </fieldset>

      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="outline" disabled={computing} onClick={onCompute}>
          <Calculator aria-hidden="true" />
          {computing ? "계산하는 중…" : "합계 계산"}
        </Button>
      </div>
      <ProblemBanner error={error} />

      {result && (
        <div className="space-y-2">
          {result.warnings.length > 0 && (
            <ul role="alert" className="space-y-1 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm" data-testid="budget-warnings">
              {result.warnings.map((w, i) => (
                <UntrustedText key={i} as="li" text={w} />
              ))}
            </ul>
          )}
          {result.problems.length > 0 && (
            <ul className="space-y-1 text-sm text-destructive" data-testid="budget-problems">
              {[...new Set(result.problems.map((p) => p.message))].map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          )}
          <div className="overflow-x-auto">
            <table className="w-full min-w-[18rem] border-collapse" data-testid="budget-total" aria-label="연구개발비 총괄표(당해연도)">
              <thead>
                <tr>
                  <th className={th}>구분</th>
                  <th className={cn(th, "text-right")}>당해연도</th>
                </tr>
              </thead>
              <tbody>
                {lines.map((ln) => (
                  <tr key={ln.key}>
                    <td className={td}>{ln.title}</td>
                    <td className={cn(td, "text-right tabular-nums")}>
                      {money(ln.amount)}
                      {ln.amount === null && ln.missing[0] && (
                        <span className="block text-xs text-muted-foreground">{ln.missing[0]}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-sm" data-testid="indirect-cap">
            과학문화활동비 상한(인건비 소계의 5%): {money(result.indirect_cap)}
          </p>
        </div>
      )}
    </section>
  );
}
