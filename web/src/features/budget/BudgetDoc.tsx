/** 제안서 "예상 연구비(안)" 편집기 — `/budget/:docId` (ADR 0115).
 *  맨 위: 근거 한 줄(조항·개정일)·연구기간·예산과목 → 비목별 표(설정 순서) → 아래 요약(실제 소요예산·총계 나란히,
 *  본문에 넣을 금액 고르기, 별첨 여부) → [저장].
 *  치는 동안 저장하지 않는다 — 입력을 멈추면 계산만 부르고(`…/compute`), [저장] 때 한 번 저장한다(`base_version` 으로 충돌 확인).
 *  화면 값이 어느 버전에서 온 것인지(`base`)를 들고 있다가 그 버전으로 저장한다 — 다른 창의 저장을 말없이 덮지 않는다.
 *  저장하는 동안 친 글은 응답이 와도 지우지 않고 "저장하지 않은 고침"으로 남긴다.
 *  계산·문구는 서버가 만든다. 모르는 값은 빈칸 그대로다(0 으로 바꾸지 않는다). 금액 단위는 천원. */
import * as React from "react";
import { isApiError } from "@/api/client";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowLeft, Plus, Save, Trash2 } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { ErrorBoundary } from "@/app/ErrorBoundary";
import { PanelFailed } from "@/app/FeaturePanels";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import {
  computeBudget,
  useBudget,
  useBudgetConfig,
  useSaveBudget,
  type BodyBasis,
  type BodySync,
  type BudgetConfig,
  type BudgetInput,
  type BudgetView,
  type CategoryConfig,
  type EstimateResult,
  type ListName,
  type Summary,
} from "./api";
import { addRow, budgetOf, COMPUTE_DELAY_MS, isDirty, money, problemAt, removeRow, rowProblems, setActivity, setCell, toggleNone } from "./model";
import { sectionsFor, type BudgetSection, type BudgetSectionProps } from "./sections";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";
const WAIT = "…";

interface Column {
  key: string;
  label: string;
  /** 숫자 칸 — 휴대전화 자판 */
  mode?: "numeric" | "decimal";
  wide?: boolean;
}

const LABOR: Column[] = [
  { key: "kind", label: "구분" },
  { key: "series", label: "직렬" },
  { key: "rank", label: "직급" },
  { key: "base", label: "대표호봉(월, 천원)", mode: "decimal" },
  { key: "rate", label: "참여율(%)", mode: "decimal" },
];
const COLUMNS: Record<ListName, Column[]> = {
  internal: LABOR,
  external: [...LABOR, { key: "amount", label: "금액(천원) 직접 넣기", mode: "numeric" }],
  equipment: [
    { key: "kind", label: "구분" },
    { key: "item", label: "품명", wide: true },
    { key: "spec", label: "규격" },
    { key: "unit", label: "단위" },
    { key: "quantity", label: "수량", mode: "decimal" },
    { key: "price", label: "단가(천원)", mode: "decimal" },
    { key: "amount", label: "금액(천원) 직접 넣기", mode: "numeric" },
    { key: "note", label: "비고", wide: true },
  ],
  commissioned: [
    { key: "task", label: "과업명", wide: true },
    { key: "type", label: "성격(용역/공동)" },
    { key: "start", label: "시작일" },
    { key: "end", label: "종료일" },
    { key: "months", label: "개월수", mode: "numeric" },
    { key: "total", label: "총액(천원)", mode: "numeric" },
    { key: "note", label: "비고", wide: true },
  ],
  indirect: [
    { key: "item", label: "내역", wide: true },
    { key: "basis", label: "산출근거", wide: true },
    { key: "amount", label: "금액(천원)", mode: "numeric" },
  ],
};
/** 산식으로 금액이 나오는 표 — 줄마다 계산한 금액을 보인다 */
const ROW_AMOUNTS: Partial<Record<ListName, keyof Pick<EstimateResult, "internal_amounts" | "external_amounts" | "equipment_amounts">>> = {
  internal: "internal_amounts",
  external: "external_amounts",
  equipment: "equipment_amounts",
};

function CategoryHead({ category }: { category: CategoryConfig }) {
  return (
    <>
      <legend className="float-left mb-1 flex w-full flex-wrap items-center gap-2 text-base font-semibold">
        <span>{category.name}</span>
        {category.badge && (
          <Badge variant="warning" data-testid={`badge-${category.input}`}>
            {category.badge}
          </Badge>
        )}
        <span className="text-xs font-normal text-muted-foreground">{category.group}</span>
      </legend>
      <p className="clear-both text-xs text-muted-foreground">
        계산: {category.formula_text}
        {category.rule ? ` · 산정기준: ${category.rule}` : ""} · 근거: {category.basis}
      </p>
    </>
  );
}

function NoneCheck({ category, value, onChange }: { category: CategoryConfig; value: BudgetInput; onChange: (next: BudgetInput) => void }) {
  return (
    <label className="inline-flex min-h-10 items-center gap-2 text-sm">
      <Checkbox checked={value.none.includes(category.input)} onChange={(e) => onChange(toggleNone(value, category.input, e.target.checked))} />
      {category.name} 해당 없음
    </label>
  );
}

function RowsBlock({
  category,
  value,
  result,
  stale,
  onChange,
}: {
  category: CategoryConfig;
  value: BudgetInput;
  result: EstimateResult;
  stale: boolean;
  onChange: (next: BudgetInput) => void;
}) {
  const list = category.input as ListName;
  const columns = COLUMNS[list];
  const amountsKey = ROW_AMOUNTS[list];
  return (
    <>
      {value[list].map((row, i) => {
        const problems = rowProblems(result.problems, `${list}.${i}`);
        return (
          <div key={i} className="space-y-2 rounded-lg border p-2.5" data-testid={`${list}-row-${i}`}>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
              {columns.map((c) => {
                const id = `budget-${list}-${i}-${c.key}`;
                const bad = problemAt(result.problems, `${list}.${i}.${c.key}`);
                return (
                  <div key={c.key} className={cn("min-w-0 space-y-1", c.wide && "col-span-2")}>
                    <Label htmlFor={id} className="text-xs">
                      {c.label}
                    </Label>
                    <Input
                      id={id}
                      aria-label={`${category.name} ${i + 1} ${c.label}`}
                      inputMode={c.mode}
                      value={row[c.key] ?? ""}
                      maxLength={c.wide ? 80 : 20}
                      aria-invalid={bad ? true : undefined}
                      onChange={(e) => onChange(setCell(value, list, i, c.key, e.target.value))}
                    />
                  </div>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              {amountsKey ? (
                <p className="text-sm">
                  금액{" "}
                  <span className="font-semibold tabular-nums" data-testid={`${list}-amount-${i}`}>
                    {stale ? WAIT : money(result[amountsKey][i])}
                  </span>
                  {category.badge && <span className="ml-1 text-xs text-muted-foreground">({category.badge})</span>}
                </p>
              ) : (
                <span />
              )}
              <Button type="button" variant="ghost" size="sm" aria-label={`${category.name} ${i + 1}번째 줄 지우기`} onClick={() => onChange(removeRow(value, list, i))}>
                <Trash2 aria-hidden="true" />
                줄 지우기
              </Button>
            </div>
            {!stale && problems.length > 0 && (
              <ul className="space-y-0.5 text-xs text-destructive" data-testid={`${list}-problems-${i}`}>
                {problems.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="outline" size="sm" onClick={() => onChange(addRow(value, list))}>
          <Plus aria-hidden="true" />
          {category.name} 줄 더하기
        </Button>
        <NoneCheck category={category} value={value} onChange={onChange} />
      </div>
    </>
  );
}

function ActivityBlock({
  category,
  config,
  value,
  result,
  stale,
  onChange,
}: {
  category: CategoryConfig;
  config: BudgetConfig;
  value: BudgetInput;
  result: EstimateResult;
  stale: boolean;
  onChange: (next: BudgetInput) => void;
}) {
  return (
    <>
      {config.activity_rows.map((r) => {
        const row = value.activity[r.key] ?? {};
        const bad = stale ? "" : problemAt(result.problems, `activity.${r.key}.amount`);
        return (
          <div key={r.key} className="grid grid-cols-1 gap-2 rounded-lg border p-2.5 sm:grid-cols-[7rem_1fr_9rem] sm:items-end">
            <p className="text-sm font-medium sm:pb-2">{r.name}</p>
            <div className="min-w-0 space-y-1">
              <Label htmlFor={`budget-activity-${r.key}-basis`} className="text-xs">
                산출근거
              </Label>
              <Input
                id={`budget-activity-${r.key}-basis`}
                aria-label={`${r.name} 산출근거`}
                value={row.basis ?? ""}
                maxLength={200}
                onChange={(e) => onChange(setActivity(value, r.key, "basis", e.target.value))}
              />
            </div>
            <div className="min-w-0 space-y-1">
              <Label htmlFor={`budget-activity-${r.key}-amount`} className="text-xs">
                금액(천원)
              </Label>
              <Input
                id={`budget-activity-${r.key}-amount`}
                aria-label={`${r.name} 금액(천원)`}
                inputMode="numeric"
                value={row.amount ?? ""}
                maxLength={20}
                aria-invalid={bad ? true : undefined}
                onChange={(e) => onChange(setActivity(value, r.key, "amount", e.target.value))}
              />
            </div>
            {bad && <p className="text-xs text-destructive sm:col-span-3">{bad}</p>}
          </div>
        );
      })}
      <NoneCheck category={category} value={value} onChange={onChange} />
    </>
  );
}

const lazyCache = new Map<string, React.ComponentType<BudgetSectionProps>>();
function sectionComponent(section: BudgetSection) {
  let found = lazyCache.get(section.id);
  if (!found) {
    found = React.lazy(section.lazy);
    lazyCache.set(section.id, found);
  }
  return found;
}

/** 다른 기능이 끼운 조각(유사과제 참고·품목 제안·도움말) — 조각마다 오류를 가둔다 */
function Slot({ slot, props }: { slot: BudgetSection["slot"]; props: BudgetSectionProps }) {
  const list = sectionsFor(slot);
  if (list.length === 0) return null;
  return (
    <>
      {list.map((s) => {
        const Component = sectionComponent(s);
        return (
          <section key={s.id} className={card} data-budget-section={s.id}>
            <ErrorBoundary resetKey={props.docId} fallback={<PanelFailed />}>
              <React.Suspense fallback={<SkeletonBlock lines={3} />}>
                <Component {...props} />
              </React.Suspense>
            </ErrorBoundary>
          </section>
        );
      })}
    </>
  );
}

function AmountCard({ title, text, missing, stale, testId, note }: { title: string; text: string; missing: string[]; stale: boolean; testId: string; note?: string }) {
  return (
    <div className="min-w-0 rounded-lg border bg-muted/40 p-3" data-testid={testId}>
      <p className="break-keep text-xs font-medium text-muted-foreground">{title}</p>
      <p className="mt-1 break-words text-xl font-bold tabular-nums sm:text-2xl">{stale ? WAIT : text}</p>
      {note && <p className="mt-1 text-xs text-muted-foreground">{note}</p>}
      {!stale && missing.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-xs text-muted-foreground">
          {missing.slice(0, 4).map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Editor({ view, config, onDirty }: { view: BudgetView; config: BudgetConfig; onDirty: (dirty: boolean) => void }) {
  const [base, setBase] = React.useState(view); // 화면 값을 만든 버전 — 이 버전으로 저장한다
  const [input, setInput] = React.useState<BudgetInput>(() => budgetOf(view.input));
  const [basis, setBasis] = React.useState(view.body_basis);
  const [account, setAccount] = React.useState(view.account);
  const [attach, setAttach] = React.useState(view.attach);
  const [result, setResult] = React.useState<EstimateResult>(view.result);
  const [summary, setSummary] = React.useState<Summary>(view.summary);
  const [appendixProblem, setAppendixProblem] = React.useState(view.appendix_problem);
  const [typed, setTyped] = React.useState(0); // 입력을 고친 횟수
  const [computed, setComputed] = React.useState(0); // 계산이 따라온 횟수
  const [computeError, setComputeError] = React.useState<unknown>(null);
  const [sync, setSync] = React.useState<BodySync | null>(null);
  const [saving, setSaving] = React.useState(false);
  const [retry, setRetry] = React.useState(false); // 저장이 버전 번호 때문에만 멈췄다 — 다시 누르면 된다
  const edits = React.useRef(0); // 고친 횟수 — 저장하는 동안 친 것이 있는지 본다
  const save = useSaveBudget(view.doc_id);
  const readOnly = !view.editable;
  const stale = typed !== computed;
  const dirty = isDirty(base, { input, body_basis: basis, account, attach });
  const ahead = view.version > base.version;
  // 버전만 오르고 입력은 같다(유사과제 연구비 찾기, ADR 0118) — 덮을 고침이 없으니 들고 있는 버전만 올린다
  const sameInput = ahead && !isDirty(base, view);
  const newer = ahead && !sameInput; // 다른 창에서 저장한 새 버전이 왔다

  React.useEffect(() => onDirty(dirty), [dirty, onDirty]);

  /** 서버의 값으로 화면을 다시 만든다 */
  const adopt = (next: BudgetView) => {
    setBase(next);
    setInput(budgetOf(next.input));
    setBasis(next.body_basis);
    setAccount(next.account);
    setAttach(next.attach);
    setResult(next.result);
    setSummary(next.summary);
    setAppendixProblem(next.appendix_problem);
    setComputeError(null);
    setComputed(typed);
  };

  // 고친 것이 없을 때 새 버전이 오면(다시 들어온 화면의 옛 캐시 → 새로 읽은 값) 화면 값을 다시 만든다.
  // 고친 것이 있으면 그대로 두고 아래에서 알린다 — 저장은 옛 버전 번호로 나가 409 가 된다.
  React.useEffect(() => {
    if (saving) return;
    if (sameInput) {
      setBase(view);
      if (isApiError(save.error) && save.error.status === 409) {
        save.reset(); // 견줄 고침이 없는 충돌이다 — "새로 불러오십시오" 대신 다시 저장하면 된다
        setRetry(true);
      }
    }
    else if (newer && !dirty) adopt(view);
  }, [sameInput, newer, dirty, saving, view]);

  const change = (next: BudgetInput) => {
    edits.current += 1;
    setInput(next);
    setTyped((n) => n + 1);
  };

  const touch = (set: () => void) => {
    edits.current += 1;
    set();
  };

  // 입력을 멈춘 뒤에만 계산을 부른다(저장하지 않는다) — 늦게 온 옛 응답은 버린다
  React.useEffect(() => {
    if (typed === computed) return;
    const mine = typed;
    const ctl = new AbortController();
    const timer = window.setTimeout(() => {
      computeBudget(view.doc_id, input, ctl.signal)
        .then((out) => {
          setResult(out.result);
          setSummary(out.summary);
          setAppendixProblem(out.appendix_problem);
          setComputeError(null);
          setComputed(mine);
        })
        .catch((err: unknown) => {
          if (ctl.signal.aborted) return;
          setComputeError(err);
          setComputed(mine);
        });
    }, COMPUTE_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
      ctl.abort();
    };
  }, [typed, computed, input, view.doc_id]);

  const onSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;
    setSync(null);
    if (!basis || account === undefined || attach === undefined) return; // 공유받은 문서 — 저장 단추도 없다
    setRetry(false);
    setSaving(true);
    const sent = edits.current;
    const out = await save.mutateAsync({ base_version: base.version, budget: input, body_basis: basis, account, attach }).catch(() => null);
    setSaving(false);
    if (!out) return;
    if (edits.current === sent) adopt(out.budget);
    else setBase(out.budget); // 저장하는 동안 고쳤다 — 화면 값은 두고, 다음 저장은 이 버전 위에
    setSync(out.body_sync);
  };

  const slotProps: BudgetSectionProps = {
    docId: view.doc_id,
    version: base.version,
    projectId: view.project_id ?? null,
    runId: view.run_id ?? null,
    config,
    input,
    result,
    dirty,
    readOnly,
    onChange: change,
  };
  const amountOf = (key: BodyBasis) => (key === "net" ? summary.net.text : key === "gross" ? summary.gross.text : "");
  const cap = summary.indirect_cap;
  const body = (view.version >= base.version ? view : base).body;
  const mismatched = body?.state === "differs"; // 고친 것이 없어도 [저장]으로 본문 금액을 맞출 수 있다

  return (
    <form onSubmit={(e) => void onSave(e)} className="space-y-4" noValidate>
      <fieldset disabled={readOnly} className="min-w-0 space-y-4">
        <legend className="sr-only">예상 연구비(안) 입력</legend>
        <section className={cn(card, "space-y-3")} aria-labelledby="budget-head-title">
          <h2 id="budget-head-title" className="text-base font-semibold">
            기준과 기본 정보 <span className="text-xs font-normal text-muted-foreground">(금액단위: {config.unit})</span>
          </h2>
          <p className="text-xs text-muted-foreground" data-testid="budget-basis">
            근거: {config.basis_line}
            {config.checked_on ? ` — ${config.checked_on} 확인` : ""}
          </p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="min-w-0 space-y-1.5">
              <Label htmlFor="budget-months">연구기간(개월)</Label>
              <Input id="budget-months" inputMode="numeric" value={input.months} maxLength={10} onChange={(e) => change({ ...input, months: e.target.value })} />
              {!stale && problemAt(result.problems, "months") && <p className="text-xs text-destructive">{problemAt(result.problems, "months")}</p>}
            </div>
            {!view.shared && (
                <div className="min-w-0 space-y-1.5">
                  <Label htmlFor="budget-account">예산과목</Label>
                  <Input id="budget-account" value={account ?? ""} maxLength={200} onChange={(e) => touch(() => setAccount(e.target.value))} />
                  <p className="text-xs text-muted-foreground">제안서 본문 "소요예산(추정액)"의 예산과목 칸에 들어갑니다. 비워 두면 제안서의 값을 그대로 둡니다.</p>
                </div>
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              빈 칸은 모르는 값이라 합계도 비워 둡니다(0 으로 치지 않습니다). 없는 비목은 '해당 없음'을 고르십시오. 성명은 적지 않습니다 — 연구계획서에서 채웁니다.
            </p>
          </section>

          <Slot slot="top" props={slotProps} />

          {config.categories.map((category) => (
            <fieldset key={category.key} className={cn(card, "min-w-0 space-y-3")} data-testid={`budget-${category.input}`}>
              <CategoryHead category={category} />
              {category.input === "activity" ? (
                <ActivityBlock category={category} config={config} value={input} result={result} stale={stale} onChange={change} />
              ) : (
                <RowsBlock category={category} value={input} result={result} stale={stale} onChange={change} />
              )}
              {category.input === "indirect" && (
                <p className={cn("text-sm", cap.over && !stale && "font-medium text-destructive")} data-testid="indirect-cap">
                  {cap.label}: {stale ? WAIT : cap.text}
                  {cap.over && !stale ? " — 넣은 금액이 상한을 넘습니다" : ""}
                </p>
              )}
            </fieldset>
          ))}

          <Slot slot="bottom" props={slotProps} />

          <section className={cn(card, "space-y-4")} aria-labelledby="budget-summary-title" data-testid="budget-summary">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="budget-summary-title" className="text-base font-semibold">
                요약
              </h2>
              <span role="status" className="text-xs text-muted-foreground" data-testid="budget-computing">
                {stale ? "계산하는 중…" : ""}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-2 sm:gap-3">
              <AmountCard title={summary.net.title} text={summary.net.text} missing={summary.net.missing} stale={stale} testId="budget-net" />
              <AmountCard title={summary.gross.title} text={summary.gross.text} missing={summary.gross.missing} stale={stale} testId="budget-gross" />
            </div>
            {summary.unpaid_note && <p className="text-xs text-muted-foreground">{summary.unpaid_note}</p>}
            <ProblemBanner error={computeError} />

            <div className="overflow-x-auto">
              <table className="w-full min-w-[17rem] border-collapse text-sm" aria-label="연구개발비 총괄표" data-testid="budget-total">
                <thead>
                  <tr>
                    <th className="border-b px-2 py-2 text-left text-xs font-semibold text-muted-foreground">비목·세목</th>
                    <th className="border-b px-2 py-2 text-right text-xs font-semibold text-muted-foreground">금액</th>
                    <th className="border-b px-2 py-2 text-left text-xs font-semibold text-muted-foreground">비고</th>
                  </tr>
                </thead>
                <tbody>
                  {summary.lines.map((ln) => (
                    <tr key={ln.key} className={cn(ln.kind !== "item" && "bg-muted/40 font-medium")}>
                      <td className="border-b px-2 py-2 align-top">{ln.title}</td>
                      <td className="border-b px-2 py-2 text-right align-top tabular-nums">{stale ? WAIT : ln.text}</td>
                      <td className="border-b px-2 py-2 align-top text-xs text-muted-foreground">
                        {ln.note}
                        {!stale && ln.amount === null && ln.missing[0] ? `${ln.note ? " · " : ""}${ln.missing[0]}` : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {!stale && summary.warnings.length > 0 && (
              <ul role="alert" className="space-y-1 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm" data-testid="budget-warnings">
                {summary.warnings.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            )}
            {!stale && summary.problems.length > 0 && (
              <ul className="space-y-1 text-sm text-destructive" data-testid="budget-problems">
                {[...new Set(summary.problems.map((p) => p.message))].map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            )}

            {!view.shared && (
            <fieldset className="space-y-2" data-testid="budget-body-basis">
              <legend className="text-sm font-semibold">본문 "소요예산(추정액)"에 넣을 금액</legend>
              {config.body_bases.map((b) => (
                <label key={b.key} className={cn("flex cursor-pointer items-start gap-3 rounded-lg border p-3", basis === b.key ? "border-primary bg-primary-soft/40" : "border-border")}>
                  <input type="radio" name="budget-body-basis" value={b.key} checked={basis === b.key} onChange={() => touch(() => setBasis(b.key))} className="mt-1 size-4" />
                  <span className="min-w-0">
                    <span className="block text-sm font-medium">{b.label}</span>
                    {b.key !== "none" && <span className="block text-sm tabular-nums text-muted-foreground">{stale ? WAIT : amountOf(b.key)}</span>}
                  </span>
                </label>
              ))}
              {body && (
                <p className={cn("text-xs", body.state === "differs" ? "font-medium text-destructive" : "text-muted-foreground")} data-testid="budget-body-state">
                  {dirty ? "저장하면 고른 금액을 제안서 본문 칸에 맞춥니다." : body.message}
                </p>
              )}
            </fieldset>
          )}

          {!view.shared && (
            <label className="flex min-h-10 items-start gap-2 text-sm">
              <Checkbox className="mt-0.5" checked={attach ?? false} onChange={(e) => touch(() => setAttach(e.target.checked))} />
              <span>
                별첨으로 붙이기
                <span className="block text-xs text-muted-foreground">제안서를 마무리할 때 한글 파일 뒤에 "{config.appendix_name}"을 붙입니다.</span>
              </span>
            </label>
          )}
          {attach && !stale && appendixProblem && (
            <p role="alert" className="break-words text-sm font-medium text-destructive" data-testid="budget-appendix-problem">
              {appendixProblem}
            </p>
          )}
        </section>
      </fieldset>

      <ProblemBanner error={save.error} />
      {retry && !newer && (
        <p role="status" className="rounded-lg border p-3 text-sm" data-testid="budget-retry">
          아직 저장되지 않았습니다. 그 사이 문서가 다시 저장되었지만 산출내역 입력은 그대로입니다 — 다시 저장해 주십시오.
        </p>
      )}
      {newer && dirty && !saving && (
        <div role="alert" className="space-y-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm" data-testid="budget-newer">
          <p>다른 창에서 이 산출내역을 먼저 저장했습니다. 지금 화면의 고침은 저장할 수 없습니다 — 필요한 값을 적어 둔 뒤 새로 불러와 주십시오.</p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              save.reset();
              adopt(view);
            }}
          >
            고침을 버리고 새로 불러오기
          </Button>
        </div>
      )}
      {sync && (sync.message || sync.note) && (
        <div role="status" className={cn("rounded-lg border p-3 text-sm", sync.applied ? "border-border" : "border-warning/40 bg-warning/10")} data-testid="budget-sync">
          {sync.message && <p>{sync.message}</p>}
          {sync.note && <p>{sync.note}</p>}
        </div>
      )}
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={(!dirty && !mismatched) || saving}>
            <Save aria-hidden="true" />
            {saving ? "저장하는 중…" : "저장"}
          </Button>
          {dirty && <span className="text-xs text-muted-foreground">저장하지 않은 고침이 있습니다 — 제안서에 들어가지 않습니다</span>}
          {!dirty && !saving && mismatched && <span className="text-xs text-muted-foreground">[저장]을 누르면 제안서 본문 칸을 맞춥니다</span>}
          {save.isSuccess && !dirty && !saving && (
            <span role="status" className="text-xs text-muted-foreground" data-testid="budget-saved">
              저장했습니다
            </span>
          )}
        </div>
      )}
    </form>
  );
}

/** 저장하지 않은 고침이 있을 때 다른 화면으로 가는 링크 — 먼저 묻는다(새 탭으로 여는 것은 묻지 않는다) */
function LeaveLink({ to, ask, className, children }: { to: string; ask: (to: string) => boolean; className: string; children: React.ReactNode }) {
  return (
    <Link
      to={to}
      className={className}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        if (ask(to)) e.preventDefault();
      }}
    >
      {children}
    </Link>
  );
}

export default function BudgetDoc() {
  const { docId = "" } = useParams();
  const navigate = useNavigate();
  const [dirty, setDirty] = React.useState(false);
  const [leaving, setLeaving] = React.useState<string | null>(null);
  const ask = (to: string) => {
    if (dirty) setLeaving(to);
    return dirty;
  };
  const q = useBudget(docId);
  const config = useBudgetConfig();
  const view = q.data?.budget;
  useCrumbTitle(view?.title ?? "");
  if (q.isLoading || config.isLoading) return <SkeletonBlock className="h-64" />;
  if (!view) return <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />;
  if (!config.data) return <ProblemBanner error={config.error ?? new Error("설정을 읽지 못했습니다.")} />;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {view.project_id && (
          <LeaveLink to={`/projects/${view.project_id}`} ask={ask} className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline">
            <ArrowLeft className="size-4" aria-hidden="true" />
            과제 폴더
          </LeaveLink>
        )}
        {view.run_id && (
          <LeaveLink to={`/runs/${view.run_id}`} ask={ask} className="inline-flex min-h-10 items-center text-sm text-muted-foreground hover:text-foreground hover:underline">
            제안서 열기
          </LeaveLink>
        )}
      </div>
      <header className={cn(card, "space-y-1")}>
        <Eyebrow>BUDGET ESTIMATE</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">{view.name}</h1>
        <p className="break-words text-sm text-muted-foreground">{view.title}</p>
        <p className="text-sm text-muted-foreground">
          제안서 본문에는 합계 금액만 들어가고, 아래 표는 별첨 "{view.appendix_name}"이 됩니다. 확정된 예산이 아니라 제안 단계의 추정입니다.
        </p>
        {view.shared && <p className="text-sm font-medium">공유받은 문서입니다 — 볼 수만 있습니다.</p>}
      </header>
      <Editor key={view.doc_id} view={view} config={config.data.config} onDirty={setDirty} />
      {leaving && (
        <Dialog
          open
          onClose={() => setLeaving(null)}
          title="저장하지 않고 나갈까요?"
          description="저장하지 않은 고침이 있습니다. 나가면 사라집니다."
          footer={
            <>
              <Button variant="outline" onClick={() => setLeaving(null)}>
                계속 고치기
              </Button>
              <Button variant="destructive" onClick={() => void navigate(leaving)}>
                저장하지 않고 나가기
              </Button>
            </>
          }
        />
      )}
    </div>
  );
}
