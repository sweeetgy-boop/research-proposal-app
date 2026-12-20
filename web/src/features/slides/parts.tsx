/** 발표자료 화면 공용 조각 (ADR 0105) */
import { Link } from "react-router";
import { ArrowLeft } from "lucide-react";

export const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

export function BackLink({ projectId }: { projectId?: string | null }) {
  if (!projectId) return null;
  return (
    <Link
      to={`/projects/${projectId}`}
      className="inline-flex min-h-10 items-center gap-1 text-sm text-muted-foreground hover:text-foreground hover:underline"
    >
      <ArrowLeft className="size-4" aria-hidden="true" />
      과제 폴더
    </Link>
  );
}
