/** 타당성 검토서·자가 점검 한 건 — `/feasibility/:docId`.
 *  검토서: 참고 등급 제안(화면에만)·4개 기준 표·필수 기재사항·중복성 표 + 서식 칸(고치기 → 저장 → 한글 파일). 확정 등급 칸은 비워 둔다.
 *  자가 점검: 같은 내용에서 등급·사유를 뺀 것(서버 응답에도 없다) + 보완 권고.
 *  입력 칸은 치는 동안 저장하지 않는다 — [저장] 을 누를 때 한 번(base_version 으로 충돌 확인). */
import * as React from "react";
import { Link, Navigate, useParams } from "react-router";
import { ArrowLeft, Copy, Download, Save, Sparkles } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { Button } from "@/components/ui/button";
import { EditorLink } from "@/features/editor/EditorLink";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { UntrustedText } from "@/components/UntrustedText";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { askRating } from "@/features/ratings/ask";
import { cn } from "@/lib/utils";
import {
  downloadHwpx,
  type FeasibilityReview,
  type FormSectionOut,
  type ReviewBody,
  type WorkDocOut,
  useFeasDoc,
  useForms,
  useSaveDoc,
  useStartReview,
} from "./api";
import {
  GRADE_LEGEND,
  MAX_CELL_CHARS,
  mergeValues,
  REVIEW_FORM,
  REVIEW_KIND,
  toText,
} from "./model";
import {
  card,
  CriteriaTable,
  Notices,
  Opinions,
  OverlapTable,
  RequiredTable,
} from "./ReviewParts";

function SuggestedGrade({
  review,
  onCopy,
}: {
  review: FeasibilityReview;
  onCopy: () => void;
}) {
  return (
    <section
      aria-labelledby="feas-grade-title"
      className={cn(card, "space-y-3 border-primary/30")}
      data-testid="suggested-grade"
    >
      <h2
        id="feas-grade-title"
        className="flex flex-wrap items-center gap-2 text-base font-semibold"
      >
        검토결과 등급
        <span className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-semibold text-primary-soft-foreground">
          참고 제안
        </span>
      </h2>
      {review.suggested_grade ? (
        <div className="flex flex-wrap items-start gap-3">
          <span
            className="grid size-12 shrink-0 place-items-center rounded-lg border-2 border-primary text-2xl font-bold"
            aria-label={`참고 제안 등급 ${review.suggested_grade}`}
          >
            {review.suggested_grade}
          </span>
          <UntrustedText
            as="p"
            className="min-w-0 flex-1 basis-48 text-sm"
            text={review.grade_reason}
          />
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          AI가 참고 등급을 내지 않았습니다(근거 부족 또는 AI 응답 없음).
        </p>
      )}
      <ul
        className="space-y-0.5 text-xs text-muted-foreground"
        aria-label="등급 범례"
      >
        {GRADE_LEGEND.map((g) => (
          <li key={g.grade}>
            {g.grade}등급 — {g.text}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">
        확정 등급은 검토자가 정합니다. 한글 파일의 등급 칸(A / B / C)은 비워
        둡니다 — 참고 등급은 이 화면에만 보입니다.
      </p>
      {review.grade_reason && (
        <Button type="button" variant="outline" size="sm" onClick={onCopy}>
          <Copy aria-hidden="true" />
          참고 사유를 사유 칸에 옮기기
        </Button>
      )}
    </section>
  );
}

function FormEditor({
  doc,
  sections,
  edits,
  setEdits,
}: {
  doc: WorkDocOut;
  sections: FormSectionOut[];
  edits: Record<string, string>;
  setEdits: React.Dispatch<React.SetStateAction<Record<string, string>>>;
}) {
  const values = doc.content.values ?? {};
  const save = useSaveDoc(doc.id);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);
  const changed = sections.filter(
    (s) => s.key in edits && toText(values[s.key]) !== edits[s.key],
  );
  const groups: { name: string; items: FormSectionOut[] }[] = [];
  for (const s of sections) {
    const last = groups[groups.length - 1];
    if (last && last.name === s.group) last.items.push(s);
    else groups.push({ name: s.group, items: [s] });
  }
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (changed.length === 0 || save.isPending) return;
    const content = {
      ...doc.content,
      values: mergeValues(values, sections, edits),
    };
    save.mutate(
      { baseVersion: doc.version, content },
      { onSuccess: () => setEdits({}) },
    );
  };
  const download = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      const out = await downloadHwpx(doc.id);
      const url = URL.createObjectURL(out.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = out.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      askRating({ source: "doc", id: doc.id });
    } catch (err) {
      setDownloadError(err);
    } finally {
      setDownloading(false);
    }
  };
  return (
    <form
      onSubmit={submit}
      aria-labelledby="feas-form-title"
      className={cn(card, "space-y-4")}
      data-testid="feas-form"
    >
      <div className="space-y-1">
        <h2 id="feas-form-title" className="text-base font-semibold">
          {doc.form_name ?? "연구과제 타당성 검토 서식"} 칸
        </h2>
        <p className="text-xs text-muted-foreground">
          한글 파일에는 이 칸들만 들어갑니다. 한 칸에 한 줄씩 문장을 적습니다.
          [저장] 을 눌러야 바뀝니다.
        </p>
      </div>
      {groups.map((g) => (
        <fieldset key={g.name || "head"} className="space-y-3">
          {g.name && (
            <legend className="mb-1 text-sm font-semibold">□ {g.name}</legend>
          )}
          {g.items.map((s) => {
            const id = `feas-${s.key}`;
            if (s.kind === "blank") {
              return (
                <div
                  key={s.key}
                  className="rounded-lg border border-dashed px-3 py-2 text-sm"
                  data-testid={`blank-${s.key}`}
                >
                  <span className="font-medium">{s.title}</span>
                  <span className="ml-2 text-xs text-muted-foreground">
                    검토자가 확정하는 칸 — 앱은 비워 둡니다
                  </span>
                </div>
              );
            }
            if (s.kind !== "text" && s.kind !== "paragraphs") return null;
            const text =
              s.key in edits ? (edits[s.key] ?? "") : toText(values[s.key]);
            const onChange = (next: string) =>
              setEdits((prev) => ({ ...prev, [s.key]: next }));
            return (
              <div key={s.key} className="space-y-1.5">
                <Label htmlFor={id}>{s.title}</Label>
                {s.kind === "text" ? (
                  <Input
                    id={id}
                    value={text}
                    maxLength={500}
                    onChange={(e) => onChange(e.target.value)}
                  />
                ) : (
                  <Textarea
                    id={id}
                    value={text}
                    rows={Math.min(8, Math.max(2, text.split("\n").length + 1))}
                    maxLength={MAX_CELL_CHARS}
                    onChange={(e) => onChange(e.target.value)}
                  />
                )}
              </div>
            );
          })}
        </fieldset>
      ))}
      <ProblemBanner error={save.error ?? downloadError} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" disabled={changed.length === 0 || save.isPending}>
          <Save aria-hidden="true" />
          {save.isPending ? "저장하는 중…" : "저장"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={downloading}
          onClick={() => void download()}
        >
          <Download aria-hidden="true" />
          {downloading ? "만드는 중…" : "한글 파일 내려받기"}
        </Button>
        {changed.length === 0 && !save.isPending && <EditorLink docRef={doc.id} />}
        {changed.length > 0 && (
          <span className="text-xs text-muted-foreground">
            고친 칸 {changed.length}개 — 저장하지 않은 고침은 파일에 들어가지
            않습니다
          </span>
        )}
        {save.isSuccess && changed.length === 0 && (
          <span role="status" className="text-xs text-muted-foreground">
            저장했습니다
          </span>
        )}
      </div>
    </form>
  );
}

function BodyParts({ body, advice }: { body: ReviewBody; advice: boolean }) {
  return (
    <>
      <Notices body={body} />
      <RequiredTable checks={body.required} />
      <CriteriaTable rows={body.criteria} overlap={body.overlap} />
      {body.overlap && <OverlapTable body={body} />}
      <section
        aria-labelledby="feas-opinions-title"
        className={cn(card, "space-y-3")}
      >
        <h2 id="feas-opinions-title" className="text-base font-semibold">
          AI 의견 (참고)
        </h2>
        <Opinions
          title="연구필요성"
          items={body.necessity}
          overlap={body.overlap}
          empty="의견 없음"
        />
        <Opinions
          title="연구개발비 소요"
          items={body.rd_cost}
          overlap={body.overlap}
          empty="의견 없음 — 제안서에 금액이 없으면 비워 둡니다"
        />
        {advice && (
          <Opinions
            title="보완 권고"
            items={body.advice}
            overlap={body.overlap}
            empty="보완할 점을 찾지 못했습니다"
          />
        )}
      </section>
    </>
  );
}

function NotReviewed({ doc }: { doc: WorkDocOut }) {
  const start = useStartReview();
  return (
    <section className={cn(card, "space-y-3")} aria-label="AI 검토 전">
      <p className="text-sm">
        올린 제안서를 읽어 두었습니다. AI 검토를 시작하면 유사과제 검색과 검토
        의견이 채워집니다.
      </p>
      <ProblemBanner error={start.error} />
      <Button
        type="button"
        disabled={start.pending}
        onClick={() => void start.run({ upload_doc_id: doc.id })}
      >
        <Sparkles aria-hidden="true" />
        {start.pending ? "AI가 검토하는 중…" : "AI 검토 시작"}
      </Button>
      <AiWaiting pending={start.pending} elapsed={start.elapsed} onCancel={start.cancel} what="AI 검토" />
      <AiCancelledNote show={start.cancelled} />
    </section>
  );
}

function Review({ doc }: { doc: WorkDocOut }) {
  const forms = useForms();
  const [edits, setEdits] = React.useState<Record<string, string>>({});
  const review = doc.content.review ?? null;
  const sections =
    forms.data?.forms.find((f) => f.id === (doc.form_id ?? REVIEW_FORM))
      ?.sections ?? [];
  const copyReason = () => {
    if (review?.grade_reason)
      setEdits((prev) => ({ ...prev, result_reason: review.grade_reason }));
  };
  return (
    <div className="space-y-4">
      {review ? (
        <SuggestedGrade review={review} onCopy={copyReason} />
      ) : (
        <NotReviewed doc={doc} />
      )}
      {review && <BodyParts body={review} advice />}
      <ProblemBanner error={forms.error} />
      {forms.isLoading ? (
        <SkeletonBlock className="h-40" />
      ) : (
        sections.length > 0 && (
          <FormEditor
            doc={doc}
            sections={sections}
            edits={edits}
            setEdits={setEdits}
          />
        )
      )}
    </div>
  );
}

export default function FeasibilityDoc() {
  const { docId = "" } = useParams();
  const q = useFeasDoc(docId);
  const doc = q.data?.doc;
  useCrumbTitle(doc?.title ?? "");
  if (q.isLoading) return <SkeletonBlock className="h-64" />;
  if (!doc)
    return (
      <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />
    );
  const isReview = doc.kind === REVIEW_KIND;
  // 받은 사람은 검토서를 고칠 수 없다 — 서식 칸을 읽는 공유 화면으로 (ADR 0125)
  if (doc.shared && isReview) return <Navigate to={`/shares/docs/${docId}`} replace />;
  const check = doc.content.check;
  return (
    <div className="space-y-4">
      <Link
        to={doc.project ? `/projects/${doc.project.id}` : "/feasibility"}
        className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        {doc.project ? "과제 폴더" : "제안서 검토"}
      </Link>
      <header className={cn(card, "space-y-1")}>
        <Eyebrow>{isReview ? "FEASIBILITY REVIEW" : "SELF CHECK"}</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">
          {doc.title}
        </h1>
        <p className="text-sm text-muted-foreground">
          {isReview
            ? "연구과제 타당성 검토 서식(수행기준 별지 제2호서식). 등급은 참고 제안이고 확정 칸은 비워 둡니다."
            : "제안서를 내기 전에 필수 기재사항과 평가 기준을 미리 봅니다. 등급은 매기지 않습니다."}
        </p>
      </header>
      {isReview ? (
        <Review doc={doc} />
      ) : check ? (
        <BodyParts body={check} advice />
      ) : (
        <p className="text-sm text-muted-foreground">점검 내용이 없습니다.</p>
      )}
    </div>
  );
}
