/** 연구과제 홍보문 — 단계 고르기(시작·중간·종료) → 단계별 자료 고르기 → 형식 고르기 → [초안 만들기] + 내 홍보문 목록.
 *  - 과제 폴더 [홍보문 만들기](`?project=<과제 id>`)로 오면 그 과제의 단계에 맞는 홍보 단계를 기본으로 고른다(바꿀 수 있다).
 *  - 메뉴로 오면 종료(공시 요약문)가 기본 — 시작·중간을 고르면 과제를 고르게 한다(과제 없이 시작·중간 홍보는 만들 수 없다).
 *  - 종료: 공시 요약문(과제명 [찾기] — 치는 동안 묻지 않는다) 또는 그 과제의 연구완료보고서.
 *  고를 수 있는 것은 서버가 정한다. 내부 번호는 화면에 그리지 않는다. */
import * as React from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { FileText, Megaphone, Search } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { relativeEdited } from "@/features/home/runView";
import { useProjects } from "@/features/projects/api";
import { useAiCall } from "@/lib/useAiCall";
import {
  makeDraft,
  usePromos,
  usePromoStored,
  useSources,
  useStages,
  type DraftIn,
  type PromoKind,
  type PromoRow,
  type PromoSourceRow,
  type PromoStage,
  type StageRow,
} from "./api";
import { askedSources, CONFIRM_NOTE, draftProblem, initialStage, KINDS, projectDraftProblem, QUERY_MAX, SHOWN_NAME, sourceMeta, STAGES } from "./model";
import { PatentNoticeView } from "./PatentNoticeView";

const ALL_KINDS: PromoKind[] = ["press", "news", "video"];

function KindsPicker({ kinds, onChange, disabled }: { kinds: PromoKind[]; onChange: (k: PromoKind[]) => void; disabled: boolean }) {
  const toggle = (k: PromoKind, on: boolean) => onChange(on ? KINDS.map((x) => x.key).filter((x) => x === k || kinds.includes(x)) : kinds.filter((x) => x !== k));
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 text-sm font-medium">만들 글</legend>
      <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:gap-4">
        {KINDS.map((k) => (
          <label key={k.key} className="flex items-center gap-2 text-sm">
            <Checkbox checked={kinds.includes(k.key)} onChange={(e) => toggle(k.key, e.target.checked)} disabled={disabled} />
            <span>
              {k.label} <span className="text-muted-foreground">— {k.help}</span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function SourcePicker({ rows, picked, onPick }: { rows: PromoSourceRow[]; picked: string | null; onPick: (id: string) => void }) {
  return (
    <fieldset className="space-y-2">
      <legend className="mb-1 text-sm font-medium">공시 요약문 고르기</legend>
      {rows.map((row, i) => {
        const id = `promo-src-${i}`;
        return (
          <label
            key={row.ref.doc_id}
            htmlFor={id}
            className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 has-[:checked]:border-primary has-[:checked]:bg-primary/5"
          >
            <input
              id={id}
              type="radio"
              name="promo-source"
              className="mt-1 size-4 shrink-0 accent-primary"
              checked={picked === row.ref.doc_id}
              onChange={() => onPick(row.ref.doc_id)}
            />
            <span className="min-w-0">
              <span className="block break-words font-medium">{row.title}</span>
              <span className="block break-words text-sm text-muted-foreground">{sourceMeta(row)}</span>
            </span>
          </label>
        );
      })}
    </fieldset>
  );
}

function useMakeDraft() {
  const stored = usePromoStored();
  const navigate = useNavigate();
  const call = useAiCall((body: DraftIn, signal) => makeDraft(body, signal));
  const run = async (body: DraftIn) => {
    const out = await call.run(body);
    if (out) {
      stored(out.promo);
      navigate(`/promo/${out.promo.doc_id}`);
    }
  };
  return { call, run };
}

function DraftFooter({
  call,
  problem,
  touched,
  onSubmit,
}: {
  call: ReturnType<typeof useMakeDraft>["call"];
  problem: string | null;
  touched: boolean;
  onSubmit: () => void;
}) {
  return (
    <>
      {touched && problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={call.error} />
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="AI 초안 작성" />
      <AiCancelledNote show={call.cancelled} />
      {!call.pending && (
        <Button type="button" onClick={onSubmit}>
          <Megaphone aria-hidden="true" />
          초안 만들기
        </Button>
      )}
    </>
  );
}

/** 종료 — 공시 요약문 하나 고르기 */
function SummaryDraftForm({ projectId }: { projectId: string }) {
  const [text, setText] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [picked, setPicked] = React.useState<string | null>(null);
  const [kinds, setKinds] = React.useState<PromoKind[]>(ALL_KINDS);
  const [touched, setTouched] = React.useState(false);
  const sources = useSources(query);
  const { call, run } = useMakeDraft();
  const qid = React.useId();
  const rows = sources.data?.sources ?? [];
  const problem = draftProblem(picked, kinds);

  const find = (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim().replace(/\s+/g, " ").slice(0, QUERY_MAX);
    setPicked(null);
    setQuery(q);
  };
  const submit = () => {
    setTouched(true);
    if (problem || call.pending || !picked) return;
    void run({
      stage: "final",
      source_ref: { doc_id: picked },
      kinds,
      project_id: projectId || null,
    });
  };

  return (
    <div className="space-y-4">
      <form onSubmit={find} className="space-y-1.5" role="search" aria-label="공시 요약문 찾기">
        <Label htmlFor={qid}>과제명</Label>
        <div className="flex flex-wrap gap-2">
          <Input
            id={qid}
            value={text}
            maxLength={QUERY_MAX * 2}
            onChange={(e) => setText(e.target.value)}
            placeholder="예: 선로 배수"
            className="min-w-0 flex-1 basis-48"
            aria-describedby={`${qid}-help`}
            disabled={call.pending}
          />
          <Button type="submit" variant="outline" disabled={!text.trim() || call.pending}>
            <Search aria-hidden="true" />
            찾기
          </Button>
        </div>
        <p id={`${qid}-help`} className="text-xs text-muted-foreground">
          완료된 과제의 공시 요약문만 나옵니다. 비공개 과제(원문 비공개 포함)·진행 중인 과제는 고를 수 없습니다.
        </p>
      </form>

      {query && sources.isPending && <SkeletonBlock lines={2} />}
      <ProblemBanner error={sources.error} onRetry={() => sources.refetch()} />
      {query && sources.data && rows.length === 0 && <p className="text-sm text-muted-foreground">고를 수 있는 공시 요약문이 없습니다. 다른 과제명으로 찾아 보십시오.</p>}
      {rows.length > 0 && <SourcePicker rows={rows} picked={picked} onPick={setPicked} />}
      {query && sources.data?.hidden_notice && (
        <p className="text-xs text-muted-foreground" data-testid="promo-hidden">
          {sources.data.hidden_notice}
        </p>
      )}
      {rows.length > 0 && <KindsPicker kinds={kinds} onChange={setKinds} disabled={call.pending} />}
      {rows.length > 0 && <DraftFooter call={call} problem={problem} touched={touched} onSubmit={submit} />}
    </div>
  );
}

/** 시작·중간·종료(과제 문서) — 과제 폴더 문서에서 자료 고르기 */
function ProjectDraftForm({ projectId, row }: { projectId: string; row: StageRow }) {
  const [picked, setPicked] = React.useState<string[]>(() => row.sources.map((s) => s.ref.doc_id));
  const [answers, setAnswers] = React.useState<Record<string, "interim" | "final">>({});
  const [kinds, setKinds] = React.useState<PromoKind[]>(ALL_KINDS);
  const [touched, setTouched] = React.useState(false);
  const { call, run } = useMakeDraft();
  const gid = React.useId();
  const asked = askedSources(row.stage, answers);
  const problem = projectDraftProblem(row.stage, projectId, [...picked, ...asked], kinds);
  const submit = () => {
    setTouched(true);
    if (problem || call.pending) return;
    const body: DraftIn = {
      stage: row.stage,
      kinds,
      project_id: projectId,
      source_docs: [...picked, ...asked],
    };
    if (Object.keys(answers).length > 0) body.report_phases = answers;
    void run(body);
  };
  const toggle = (id: string, on: boolean) =>
    setPicked((p) => (on ? row.sources.map((s) => s.ref.doc_id).filter((x) => x === id || p.includes(x)) : p.filter((x) => x !== id)));
  const empties =
    row.empty.length > 0 ? (
      <div className="space-y-1 text-sm" data-testid="promo-empty-reports">
        {row.empty.map((e) => (
          <p key={e.ref.doc_id} className="break-words text-muted-foreground">
            {e.title || "제목 없는 보고서"} — {row.empty_notice}
          </p>
        ))}
      </div>
    ) : null;
  if (row.missing)
    return (
      <div className="space-y-2">
        <p className="text-sm text-muted-foreground">{row.missing}</p>
        {empties}
      </div>
    );
  return (
    <div className="space-y-4">
      {empties}
      {row.ask.length > 0 && (
        <fieldset className="space-y-2" data-testid="promo-ask-phase">
          <legend className="mb-1 text-sm font-medium">중간·완료를 알 수 없는 보고서</legend>
          {row.ask_notice && <p className="text-xs text-muted-foreground">{row.ask_notice}</p>}
          {row.ask.map((s) => (
            <div key={s.ref.doc_id} role="radiogroup" aria-label={`${s.title || "제목 없는 보고서"} — 중간·완료`} className="rounded-lg border p-3 text-sm">
              <p className="break-words font-medium">{s.title || "제목 없는 보고서"}</p>
              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
                {(["interim", "final"] as const).map((phase) => (
                  <label key={phase} className="flex items-center gap-2">
                    <input
                      type="radio"
                      name={`${gid}-${s.ref.doc_id}`}
                      className="size-4 accent-primary"
                      checked={answers[s.ref.doc_id] === phase}
                      onChange={() => setAnswers((a) => ({ ...a, [s.ref.doc_id]: phase }))}
                      disabled={call.pending}
                    />
                    {phase === "interim" ? "중간 보고서" : "완료 보고서"}
                  </label>
                ))}
              </div>
            </div>
          ))}
        </fieldset>
      )}
      {row.sources.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">자료 고르기</legend>
          {row.sources.map((s) => (
            <label key={s.ref.doc_id} className="flex items-start gap-3 rounded-lg border p-3 text-sm">
              <Checkbox checked={picked.includes(s.ref.doc_id)} onChange={(e) => toggle(s.ref.doc_id, e.target.checked)} disabled={call.pending} className="mt-0.5" />
              <span className="min-w-0">
                <span className="block font-medium">{s.kind_label}</span>
                <span className="block break-words text-muted-foreground">{s.title || "제목 없음"}</span>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <KindsPicker kinds={kinds} onChange={setKinds} disabled={call.pending} />
      <p className="text-xs text-muted-foreground">{CONFIRM_NOTE}</p>
      <DraftFooter call={call} problem={problem} touched={touched} onSubmit={submit} />
    </div>
  );
}

function ProjectPicker({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const q = useProjects();
  const id = React.useId();
  const projects = (q.data?.projects ?? []).filter((p) => !p.archived);
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>과제</Label>
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} aria-describedby={`${id}-help`}>
        <option value="">과제를 고르십시오</option>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            {p.title || "제목 없는 과제"}
          </option>
        ))}
      </Select>
      <p id={`${id}-help`} className="text-xs text-muted-foreground">
        시작·중간 홍보문은 과제 폴더의 문서(연구계획서·제안서·중간보고서·중간보고회 발표자료)로만 만듭니다.
      </p>
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
    </div>
  );
}

function NewDraft({ fromProject }: { fromProject: string }) {
  const [chosenProject, setChosenProject] = React.useState("");
  const projectId = fromProject || chosenProject;
  const opts = useStages(projectId);
  const [stage, setStage] = React.useState<PromoStage | null>(null);
  const [finalFrom, setFinalFrom] = React.useState<"summary" | "project">("summary");
  const current: PromoStage = stage ?? initialStage(opts.data, !!fromProject);
  const row = opts.data?.stages.find((r) => r.stage === current);
  const needsProject = current !== "final" && !projectId;
  const finalHasReport = current === "final" && !!row && row.sources.length > 0;
  const useReport = finalHasReport && finalFrom === "project";
  const gid = React.useId();
  const currentLabel = STAGES.find((s) => s.key === current)?.label ?? "";

  return (
    <div className="space-y-4 rounded-xl border bg-card p-4 shadow-card">
      {opts.data && (
        <p className="break-words text-sm">
          과제: <span className="font-medium">{opts.data.project.title || "제목 없는 과제"}</span>
          {stage === null && <span className="text-muted-foreground"> — 과제 단계에 맞춰 '{currentLabel}'을 골라 두었습니다. 바꿀 수 있습니다.</span>}
        </p>
      )}
      <fieldset className="space-y-2">
        <legend className="mb-1 text-sm font-medium">홍보 단계</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {STAGES.map((s) => (
            <label key={s.key} className="flex cursor-pointer items-start gap-2 rounded-lg border p-3 text-sm has-[:checked]:border-primary has-[:checked]:bg-primary/5">
              <input
                type="radio"
                name={`${gid}-stage`}
                className="mt-1 size-4 shrink-0 accent-primary"
                checked={current === s.key}
                onChange={() => setStage(s.key)}
                aria-label={`홍보 단계 ${s.label}`}
              />
              <span className="min-w-0">
                <span className="block font-semibold">{s.label}</span>
                <span className="block break-words text-xs text-muted-foreground">{s.help}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      {!fromProject && (current !== "final" || chosenProject) && <ProjectPicker value={chosenProject} onChange={setChosenProject} />}
      {projectId && opts.isPending && <SkeletonBlock lines={2} />}
      <ProblemBanner error={opts.error} onRetry={() => opts.refetch()} />
      {row && <PatentNoticeView caution={row.caution} />}

      {finalHasReport && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">종료 홍보 자료</legend>
          <div className="flex flex-col gap-2 sm:flex-row sm:gap-4">
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" name={`${gid}-final`} className="size-4 accent-primary" checked={finalFrom === "summary"} onChange={() => setFinalFrom("summary")} />
              공시 요약문
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="radio" name={`${gid}-final`} className="size-4 accent-primary" checked={finalFrom === "project"} onChange={() => setFinalFrom("project")} />이
              과제의 연구완료보고서
            </label>
          </div>
        </fieldset>
      )}

      {needsProject ? null : current === "final" && !useReport ? (
        <SummaryDraftForm projectId={projectId} />
      ) : row ? (
        <ProjectDraftForm key={`${projectId}-${current}`} projectId={projectId} row={row} />
      ) : null}
    </div>
  );
}

function PromoRowItem({ row }: { row: PromoRow }) {
  return (
    <li className="rounded-xl border bg-card p-4 shadow-card">
      <Link to={`/promo/${row.doc_id}`} className="break-words text-base font-semibold underline-offset-4 hover:underline focus-visible:underline">
        {row.source_title || row.title || "제목 없는 홍보문"}
      </Link>
      <p className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-sm text-muted-foreground">
        <span>홍보 단계 {row.stage_label || "종료"}</span>
        {row.confirmed === false && <span>공개 확인 전</span>}
        {row.kinds.length > 0 && <span>{row.kinds.join(" · ")}</span>}
        {row.source_year && <span>{row.source_year}</span>}
        {row.updated_at && <span>{relativeEdited(row.updated_at)}</span>}
      </p>
    </li>
  );
}

export default function PromoList() {
  const [params] = useSearchParams();
  const projectId = params.get("project") ?? "";
  const q = usePromos();
  const promos = q.data?.promos ?? [];
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{SHOWN_NAME}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          과제의 시작·중간·종료 단계에 맞춰 보도자료·사내 소식·영상 대본 초안을 만듭니다. 자료에 없는 성과·수치·기관·인용은 넣지 않고, 사람 이름과 문의처는 쓰지 않습니다.
          초안은 홍보 담당이 확인한 뒤에 배포합니다.
        </p>
      </div>
      <NewDraft key={projectId} fromProject={projectId} />
      <h2 className="pt-2 text-lg font-semibold">내 홍보문</h2>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {q.data && promos.length === 0 && <EmptyState icon={FileText} title="아직 만든 홍보문이 없습니다" description="위에서 홍보 단계와 자료를 고르십시오." />}
      {promos.length > 0 && (
        <ul className="space-y-3" aria-label="내 홍보문 목록">
          {promos.map((r) => (
            <PromoRowItem key={r.doc_id} row={r} />
          ))}
        </ul>
      )}
    </div>
  );
}
