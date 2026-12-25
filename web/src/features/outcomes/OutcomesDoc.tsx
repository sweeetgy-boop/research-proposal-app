/** 예상 성과(안) 한 건 화면 (ADR 0097) — 과제 폴더 문서 카드에서 연다. 고르기는 여기서도 저장할 수 있고, 연구계획서에
 *  넣는 것은 연구계획서 화면의 패널에서 한다. */
import { Link, useParams } from "react-router";
import { ArrowLeft } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { useOutcomes } from "./api";
import { OutcomesCard } from "./OutcomesCard";
import { PLAN_HINT } from "./suggest";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

export default function OutcomesDoc() {
  const { docId = "" } = useParams();
  const q = useOutcomes(docId);
  const view = q.data?.outcomes;
  useCrumbTitle(view?.title ?? "");
  if (q.isPending) return <SkeletonBlock className="h-64" />;
  if (!view) return <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />;
  return (
    <div className="space-y-4">
      {view.project_id && (
        <Link to={`/projects/${view.project_id}`} className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline">
          <ArrowLeft className="size-4" aria-hidden="true" />
          과제 폴더
        </Link>
      )}
      <header className={`${card} space-y-1`}>
        <Eyebrow>EXPECTED OUTCOMES</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">{view.title}</h1>
      </header>
      <section className={card} aria-labelledby="outcomes-doc-list">
        <h2 id="outcomes-doc-list" className="sr-only">
          종류별 성과
        </h2>
        <OutcomesCard view={view} hint={PLAN_HINT} />
      </section>
    </div>
  );
}
