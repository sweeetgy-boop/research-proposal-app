/** 과제 폴더 패널 "연구보고서(최종보고서)" — 여기서 시작한다. 별지 제6호 보고서와 다른 문서라는 설명은 서버의 글이다. */
import * as React from "react";
import { Link, useNavigate } from "react-router";
import { ArrowRight, BookOpenText } from "lucide-react";
import type { ProjectRef } from "@/app/feature";
import { roleAllows } from "@/app/registry";
import { useSessionRole } from "@/auth/useSession";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { openDocs } from "@/lib/lockedDoc";
import { type NewReport, useAbout, useCreateReport } from "./api";
import { KIND, STAFF_ONLY } from "./model";

export default function ProjectPanel({ project }: { project: ProjectRef }) {
  const id = React.useId();
  const about = useAbout();
  const navigate = useNavigate();
  const create = useCreateReport(project.id);
  const staff = roleAllows("staff", useSessionRole());
  const [title, setTitle] = React.useState(project.title ?? "");
  const [kind, setKind] = React.useState<NonNullable<NewReport["report_kind"]>>("final");
  const [field, setField] = React.useState<NonNullable<NewReport["field"]>>("technology");
  const docs = openDocs(project.documents).filter((d) => d.kind === KIND);
  const start = (e: React.FormEvent) => {
    e.preventDefault();
    if (create.isPending) return;
    create.mutate({ title, report_kind: kind, field }, { onSuccess: (out) => navigate(`/final-reports/${encodeURIComponent(out.final_report.doc_id)}`) });
  };
  return (
    <section aria-labelledby={`${id}-title`} className="space-y-3" data-testid="final-report-panel">
      <h2 id={`${id}-title`} className="flex items-center gap-2 text-lg font-bold tracking-tight">
        <BookOpenText className="size-5" aria-hidden="true" />
        연구보고서(최종보고서)
      </h2>
      {about.data && <p className="text-sm text-muted-foreground">{about.data.about}</p>}
      <ProblemBanner error={about.error} onRetry={() => void about.refetch()} />
      {docs.length > 0 && (
        <ul className="divide-y rounded-lg border">
          {docs.map((d) => (
            <li key={d.doc_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
              <span className="min-w-0 flex-1 basis-40 break-words text-sm font-medium">{d.title}</span>
              <Link to={`/final-reports/${encodeURIComponent(d.doc_id)}`} className={buttonVariants({ variant: "outline", size: "sm" })} aria-label={`열기 — ${d.title}`}>
                열기
                <ArrowRight aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={start} className="space-y-3 rounded-lg border border-dashed p-3">
        <fieldset disabled={!staff || create.isPending} className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_9rem_9rem]">
          <legend className="sr-only">새 연구보고서</legend>
          <div className="space-y-1">
            <Label htmlFor={`${id}-name`}>보고서 제목</Label>
            <Input id={`${id}-name`} value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor={`${id}-kind`}>종류</Label>
            <Select id={`${id}-kind`} value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
              <option value="final">최종보고서</option>
              <option value="interim">중간보고서</option>
            </Select>
          </div>
          <div className="space-y-1">
            <Label htmlFor={`${id}-field`}>분야</Label>
            <Select id={`${id}-field`} value={field} onChange={(e) => setField(e.target.value as typeof field)}>
              <option value="technology">기술연구</option>
              <option value="management">경영연구</option>
            </Select>
          </div>
        </fieldset>
        <Button type="submit" disabled={!staff || create.isPending}>
          {create.isPending ? "만드는 중…" : "연구보고서(최종보고서) 만들기"}
        </Button>
        {!staff && <p className="text-sm text-muted-foreground">{STAFF_ONLY}</p>}
        <ProblemBanner error={create.error} />
      </form>
    </section>
  );
}
