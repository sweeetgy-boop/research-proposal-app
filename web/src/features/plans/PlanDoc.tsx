/** 연구계획서·평가 기준 자가 점검 한 건 — `/plans/:docId` (ADR 0095).
 *  연구계획서: 중복 여부(참고)·선행연구 표(유사과제 검색 결과, 고치지 않음)·연도별 목표 안내·서식 칸 고치기·연구개발비 표
 *  → [저장] → 한글 파일. 서명하는 칸은 비워 둔다. 입력 칸은 치는 동안 저장하지 않는다(base_version 으로 충돌 확인). */
import * as React from "react";
import { Link, Navigate, useParams } from "react-router";
import { ClipboardCheck, Download, Plus, Save, Trash2 } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { Button, buttonVariants } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { cn } from "@/lib/utils";
import {
  type BudgetInput,
  type BudgetResult,
  downloadHwpx,
  type FormSectionOut,
  type PlanDocOut,
  type TableRow,
  useComputeBudget,
  useForms,
  usePlanDoc,
  useSaveDoc,
} from "./api";
import { BudgetEditor } from "./BudgetEditor";
import { budgetOf, CHECK_KEYS, editableSections, mergeValues, PLAN_FORM, ROW_TABLES, SELF_EVAL_KIND, toggleKey, toKeys, toText } from "./model";
import { askRating } from "@/features/ratings/ask";
import { downloadBlob } from "./download";
import { BackLink, card, NoticeList, td, th } from "./parts";
import { SelfEvalView } from "./SelfEvalView";
import { FeaturePanels } from "@/app/FeaturePanels";
import { EditorLink } from "@/features/editor/EditorLink";

const MAX_CELL_CHARS = 20_000;

function OverlapPart({ doc }: { doc: PlanDocOut }) {
  const plan = doc.content.plan;
  const values = doc.content.values ?? {};
  const prior = (values.prior_research as TableRow[] | undefined) ?? [];
  const reason = toText(values.overlap_reason);
  return (
    <section aria-labelledby="plan-overlap-title" className={cn(card, "space-y-3")} data-testid="plan-overlap">
      <h2 id="plan-overlap-title" className="text-base font-semibold">
        1-나. 선행연구·중복 여부 <span className="text-xs font-normal text-muted-foreground">유사과제 검색 결과 — 앱이 채운 칸</span>
      </h2>
      {plan?.overlap_reading && <UntrustedText as="p" className="text-sm" text={`참고: ${plan.overlap_reading}`} />}
      {reason && <UntrustedText as="p" className="text-sm text-muted-foreground" text={`판정사유: ${reason}`} />}
      {prior.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[18rem] border-collapse" aria-label="선행연구 및 유사연구 실적">
            <thead>
              <tr>
                <th className={th}>연구개발 내용</th>
                <th className={th}>연구수행기관·활용현황</th>
              </tr>
            </thead>
            <tbody>
              {prior.map((r, i) => (
                <tr key={i}>
                  <td className={td}>
                    <UntrustedText text={r.content ?? ""} />
                  </td>
                  <td className={cn(td, "text-muted-foreground")}>빈칸 — 직접 적습니다</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">선행연구 표에 옮긴 과제가 없습니다.</p>
      )}
      <p className="rounded-lg border border-dashed px-3 py-2 text-xs text-muted-foreground" data-testid="sign-blank">
        중복성 여부 표시(일부중복·상당중복·중복되지 않음)와 제출자 소속·직·성명·날인은 서명하는 칸이라 비워 둡니다.
      </p>
    </section>
  );
}

function RowTableEditor({
  section,
  rows,
  onChange,
}: {
  section: FormSectionOut;
  rows: TableRow[];
  onChange: (rows: TableRow[]) => void;
}) {
  const columns = section.columns ?? [];
  return (
    <fieldset className="space-y-2" data-testid={`table-${section.key}`}>
      <legend className="text-sm font-semibold">{section.title}</legend>
      {rows.map((row, i) => (
        <div key={i} className="grid grid-cols-1 gap-2 rounded-lg border p-2 sm:grid-cols-2 lg:grid-cols-4">
          {columns.map((c) => (
            <div key={c.key} className="min-w-0 space-y-1">
              <Label htmlFor={`${section.key}-${i}-${c.key}`} className="text-xs">
                {c.title}
              </Label>
              <Input
                id={`${section.key}-${i}-${c.key}`}
                value={row[c.key] ?? ""}
                maxLength={2000}
                onChange={(e) => onChange(rows.map((r, n) => (n === i ? { ...r, [c.key]: e.target.value } : r)))}
              />
            </div>
          ))}
          <div className="flex items-end">
            <Button type="button" variant="ghost" size="sm" aria-label={`${section.title} ${i + 1}번째 줄 지우기`} onClick={() => onChange(rows.filter((_, n) => n !== i))}>
              <Trash2 aria-hidden="true" />
              줄 지우기
            </Button>
          </div>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" onClick={() => onChange([...rows, {}])}>
        <Plus aria-hidden="true" />
        {section.title} 줄 더하기
      </Button>
    </fieldset>
  );
}

/** 체크 칸 — 실용화방안 가~차. 사용자가 체크한 것만 문서에 들어간다 (ADR 0123) */
function CheckEditor({ section, value, onChange }: { section: FormSectionOut; value: string[]; onChange: (keys: string[]) => void }) {
  return (
    <fieldset className="space-y-2" data-testid={`check-${section.key}`}>
      <legend className="text-sm font-semibold">{section.title}</legend>
      <p className="text-xs text-muted-foreground">직접 체크한 항목만 문서에 들어갑니다. 여러 개를 고를 수 있습니다.</p>
      <div className="grid gap-1 sm:grid-cols-2">
        {(section.options ?? []).map((o) => (
          <Label key={o.key} className="flex min-h-10 items-start gap-2 font-normal leading-snug">
            <Checkbox className="mt-0.5" checked={value.includes(o.key)} onChange={() => onChange(toggleKey(section, value, o.key))} />
            <span className="min-w-0 break-words">{o.title}</span>
          </Label>
        ))}
      </div>
    </fieldset>
  );
}

function PlanView({ doc, sections, onDirty }: { doc: PlanDocOut; sections: FormSectionOut[]; /** 저장하지 않은 고침이 생기거나 없어졌다 */ onDirty: (dirty: boolean) => void }) {
  const values = doc.content.values ?? {};
  const plan = doc.content.plan;
  const [edits, setEdits] = React.useState<Record<string, string>>({});
  const [tables, setTables] = React.useState<Record<string, TableRow[]>>({});
  const [checks, setChecks] = React.useState<Record<string, string[]>>({});
  const [budget, setBudget] = React.useState<BudgetInput>(() => budgetOf(doc.content.budget));
  const [budgetResult, setBudgetResult] = React.useState<BudgetResult | null>(doc.content.budget_result ?? null);
  const [budgetDirty, setBudgetDirty] = React.useState(false);
  const compute = useComputeBudget(doc.id);
  const save = useSaveDoc(doc.id);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);

  const editable = editableSections(sections);
  const rowTables = sections.filter((s) => s.kind === "table" && ROW_TABLES.includes(s.key));
  const checkCells = sections.filter((s) => s.kind === "choice" && CHECK_KEYS.includes(s.key));
  const changed = Object.keys(edits).length + Object.keys(checks).length + Object.keys(tables).length + (budgetDirty ? 1 : 0);

  React.useEffect(() => {
    onDirty(changed > 0);
    return () => onDirty(false);
  }, [changed, onDirty]);

  const runCompute = () => {
    void compute.mutateAsync(budget).then((out) => setBudgetResult(out.result)).catch(() => undefined);
  };
  const onSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const next = mergeValues(values, sections, edits, tables, checks);
    const out = await save.mutateAsync({ baseVersion: doc.version, content: { ...doc.content, values: next, budget } }).catch(() => null);
    if (!out) return;
    setEdits({});
    setTables({});
    setChecks({});
    setBudgetDirty(false);
    setBudget(budgetOf(out.doc.content.budget));
    setBudgetResult(out.doc.content.budget_result ?? null);
  };
  const download = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      const out = await downloadHwpx(doc.id);
      downloadBlob(out.blob, out.filename);
      askRating({ source: "doc", id: doc.id });
    } catch (err) {
      setDownloadError(err);
    } finally {
      setDownloading(false);
    }
  };
  const groups: { name: string; items: FormSectionOut[] }[] = [];
  for (const s of [...editable, ...rowTables, ...checkCells].sort((a, b) => sections.indexOf(a) - sections.indexOf(b))) {
    const last = groups[groups.length - 1];
    if (last && last.name === s.group) last.items.push(s);
    else groups.push({ name: s.group, items: [s] });
  }
  return (
    <form onSubmit={(e) => void onSave(e)} className="space-y-4">
      <NoticeList items={plan?.notices ?? []} testId="plan-notices" />
      <OverlapPart doc={doc} />
      {(plan?.goal_hints?.length ?? 0) > 0 && (
        <section aria-labelledby="goal-hints-title" className={cn(card, "space-y-2 border-warning/40")} data-testid="goal-hints">
          <h2 id="goal-hints-title" className="text-base font-semibold">연도별 목표 — 정량 수치가 필요한 칸</h2>
          <ul className="space-y-2 text-sm">
            {plan?.goal_hints.map((h) => (
              <li key={h.year}>
                <span className="font-medium">{h.year}</span>: {h.hint}
                {h.draft && (
                  <UntrustedText as="p" className="text-xs text-muted-foreground" text={`AI 초안(참고, 칸에 넣지 않았습니다): ${h.draft}`} />
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="plan-form-title" className={cn(card, "space-y-4")} data-testid="plan-form">
        <div className="space-y-1">
          <h2 id="plan-form-title" className="text-base font-semibold">{doc.form_name ?? "연구계획서"} 칸</h2>
          <p className="text-xs text-muted-foreground">
            한 칸에 한 줄씩 문장을 적습니다. 과제명 칸 뒤에는 양식에 "연구"가 이미 인쇄되어 있습니다. [저장]을 눌러야 바뀝니다.
          </p>
        </div>
        {groups.map((g) => (
          <fieldset key={g.name || "head"} className="space-y-3">
            {g.name && <legend className="mb-1 text-sm font-semibold">{g.name}</legend>}
            {g.items.map((s) => {
              if (s.kind === "table") {
                const rows = tables[s.key] ?? ((values[s.key] as TableRow[] | undefined) ?? []);
                return <RowTableEditor key={s.key} section={s} rows={rows} onChange={(r) => setTables((p) => ({ ...p, [s.key]: r }))} />;
              }
              if (s.kind === "choice") {
                return <CheckEditor key={s.key} section={s} value={checks[s.key] ?? toKeys(values[s.key])} onChange={(k) => setChecks((p) => ({ ...p, [s.key]: k }))} />;
              }
              const id = `plan-${s.key}`;
              const text = s.key in edits ? (edits[s.key] ?? "") : toText(values[s.key]);
              const onChange = (next: string) => setEdits((p) => ({ ...p, [s.key]: next }));
              const fromProject = plan?.from_project?.includes(s.key) ?? false;
              return (
                <div key={s.key} className="space-y-1.5">
                  <Label htmlFor={id}>{s.title}</Label>
                  {fromProject && (
                    <p id={`${id}-from-project`} className="text-xs text-muted-foreground" data-testid={`from-project-${s.key}`}>
                      과제의 착수일·완료예정일로 앱이 채운 칸 — 고칠 수 있습니다
                    </p>
                  )}
                  {s.kind === "text" ? (
                    <Input id={id} value={text} maxLength={500} aria-describedby={fromProject ? `${id}-from-project` : undefined} onChange={(e) => onChange(e.target.value)} />
                  ) : (
                    <Textarea id={id} value={text} rows={Math.min(8, Math.max(2, text.split("\n").length + 1))} maxLength={MAX_CELL_CHARS} aria-describedby={fromProject ? `${id}-from-project` : undefined} onChange={(e) => onChange(e.target.value)} />
                  )}
                </div>
              );
            })}
          </fieldset>
        ))}
      </section>
      <BudgetEditor
        value={budget}
        onChange={(next) => {
          setBudget(next);
          setBudgetDirty(true);
        }}
        result={budgetResult}
        onCompute={runCompute}
        computing={compute.isPending}
        error={compute.error}
      />
      <FeaturePanels slot="plan" props={{ planDocId: doc.id, planVersion: doc.version, projectId: doc.project?.id ?? null, dirty: changed > 0 }} />
      <ProblemBanner error={save.error ?? downloadError} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={changed === 0 || save.isPending}>
          <Save aria-hidden="true" />
          {save.isPending ? "저장하는 중…" : "저장"}
        </Button>
        <Button type="button" variant="outline" disabled={downloading} onClick={() => void download()}>
          <Download aria-hidden="true" />
          {downloading ? "만드는 중…" : "한글 파일 내려받기"}
        </Button>
        <Link to={`/plans/${doc.id}/self-eval`} className={buttonVariants({ variant: "outline" })}>
          <ClipboardCheck aria-hidden="true" />
          평가 기준으로 자가 점검
        </Link>
        {changed > 0 && <span className="text-xs text-muted-foreground">저장하지 않은 고침이 있습니다 — 파일에 들어가지 않습니다</span>}
        {save.isSuccess && changed === 0 && (
          <span role="status" className="text-xs text-muted-foreground">
            저장했습니다
          </span>
        )}
      </div>
    </form>
  );
}

export default function PlanDoc() {
  const { docId = "" } = useParams();
  const q = usePlanDoc(docId);
  const forms = useForms();
  const doc = q.data?.doc;
  const [dirty, setDirty] = React.useState(false);
  useCrumbTitle(doc?.title ?? "");
  if (q.isLoading) return <SkeletonBlock className="h-64" />;
  if (!doc) return <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />;
  // 받은 사람은 고칠 수 없다 — 서식 칸을 읽는 공유 화면으로 (ADR 0125)
  if (doc.shared) return <Navigate to={`/shares/docs/${docId}`} replace />;
  const isEval = doc.kind === SELF_EVAL_KIND;
  const sections = forms.data?.forms.find((f) => f.id === (doc.form_id ?? PLAN_FORM))?.sections ?? [];
  return (
    <div className="space-y-4">
      <BackLink projectId={doc.project?.id} />
      <header className={cn(card, "space-y-1")}>
        <Eyebrow>{isEval ? "SELF EVALUATION" : "RESEARCH PLAN"}</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">{doc.title}</h1>
        <p className="text-sm text-muted-foreground">
          {isEval
            ? "연구개발과제 평가서(수행기준 별지 제4호서식) 항목으로 미리 점검합니다. 점수는 참고용입니다."
            : "연구계획서(세칙 별지 제3호서식). 제안서에서 옮긴 칸과 AI 초안을 고친 뒤 저장합니다."}
        </p>
        {/* 여기서 고치고 저장하지 않은 글은 편집 화면으로 넘어가지 않는다 — 저장한 뒤에만 (④ 와 같다) */}
        {!isEval && !dirty && <EditorLink docRef={docId} />}
      </header>
      {isEval ? (
        doc.content.eval ? (
          <SelfEvalView doc={doc} result={doc.content.eval} />
        ) : (
          <p className="text-sm text-muted-foreground">점검 내용이 없습니다.</p>
        )
      ) : forms.isLoading ? (
        <SkeletonBlock className="h-40" />
      ) : (
        <>
          <ProblemBanner error={forms.error} />
          <PlanView doc={doc} sections={sections} onDirty={setDirty} />
        </>
      )}
    </div>
  );
}
