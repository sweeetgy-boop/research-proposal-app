/** 성과 홍보문 — 공시 요약문 고르기 → 갈래 고르기 → [초안 만들기] + 내 홍보문 목록.
 *  고를 수 있는 것은 완료 과제의 공시 요약문뿐(서버가 정한다). 과제명은 [찾기]를 누를 때만 찾는다(치는 동안 묻지 않는다).
 *  `?project=<과제 id>` 로 오면 새 초안을 그 과제 폴더에 단다. */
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
import { SkeletonBlock } from "@/components/ui/skeleton";
import { relativeEdited } from "@/features/home/runView";
import { useAiCall } from "@/lib/useAiCall";
import { makeDraft, usePromos, usePromoStored, useSources, type DraftIn, type PromoKind, type PromoRow, type PromoSourceRow } from "./api";
import { draftProblem, KINDS, QUERY_MAX, sourceMeta } from "./model";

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

function NewDraftForm({ projectId }: { projectId: string }) {
  const [text, setText] = React.useState("");
  const [query, setQuery] = React.useState("");
  const [picked, setPicked] = React.useState<string | null>(null);
  const [kinds, setKinds] = React.useState<PromoKind[]>(["press", "news", "video"]);
  const [touched, setTouched] = React.useState(false);
  const sources = useSources(query);
  const stored = usePromoStored();
  const navigate = useNavigate();
  const call = useAiCall((body: DraftIn, signal) => makeDraft(body, signal));
  const qid = React.useId();
  const rows = sources.data?.sources ?? [];
  const problem = draftProblem(picked, kinds);

  const find = (e: React.FormEvent) => {
    e.preventDefault();
    const q = text.trim().replace(/\s+/g, " ").slice(0, QUERY_MAX);
    setPicked(null);
    setQuery(q);
  };
  const toggle = (k: PromoKind, on: boolean) => setKinds((ks) => (on ? KINDS.map((x) => x.key).filter((x) => x === k || ks.includes(x)) : ks.filter((x) => x !== k)));
  const submit = async () => {
    setTouched(true);
    if (problem || call.pending || !picked) return;
    const out = await call.run({ source_ref: { doc_id: picked }, kinds, project_id: projectId || null });
    if (out) {
      stored(out.promo);
      navigate(`/promo/${out.promo.doc_id}`);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border bg-card p-4 shadow-card">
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

      {rows.length > 0 && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">만들 글</legend>
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:gap-4">
            {KINDS.map((k) => (
              <label key={k.key} className="flex items-center gap-2 text-sm">
                <Checkbox checked={kinds.includes(k.key)} onChange={(e) => toggle(k.key, e.target.checked)} disabled={call.pending} />
                <span>
                  {k.label} <span className="text-muted-foreground">— {k.help}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {touched && problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={call.error} />
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="AI 초안 작성" />
      <AiCancelledNote show={call.cancelled} />
      {rows.length > 0 && !call.pending && (
        <Button type="button" onClick={() => void submit()}>
          <Megaphone aria-hidden="true" />
          초안 만들기
        </Button>
      )}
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
        <h1 className="text-2xl font-bold tracking-tight">성과 홍보문</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          완료된 과제의 공시 요약문을 골라 보도자료·사내 소식·영상 대본 초안을 만듭니다. 요약문에 없는 성과·수치·기관·인용은 넣지 않고, 사람
          이름과 문의처는 쓰지 않습니다. 초안은 홍보 담당이 확인한 뒤에 배포합니다.
        </p>
      </div>
      <NewDraftForm projectId={projectId} />
      <h2 className="pt-2 text-lg font-semibold">내 홍보문</h2>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {q.data && promos.length === 0 && (
        <EmptyState icon={FileText} title="아직 만든 홍보문이 없습니다" description="위에서 과제명을 찾아 공시 요약문을 고르십시오." />
      )}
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
