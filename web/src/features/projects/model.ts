/** 과제 폴더 화면의 순수 규칙 — 기한 글자, 날짜 표시, 문서 상태 칩, 단계 진행률. 화면은 이 함수만 부른다. */
import type { DeadlineRef, DocRef, ProjectRef, StageStep } from "@/app/feature";
import type { StudioStatus } from "@/components/ui/status-chip";
import { chipLabel, chipStatus } from "@/features/home/runView";
import type { RunStatus } from "@/api/types";

export const UNTITLED = "제목 미정";
export const UNKNOWN_KIND = "문서";

export const projectTitle = (p: Pick<ProjectRef, "title">): string => p.title?.trim() || UNTITLED;

/** "2027-03-01" → "2027. 3. 1." (꼴이 다르면 받은 글자 그대로) */
export function formatDay(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso ?? "");
  if (!m) return iso ?? "";
  return `${Number(m[1])}. ${Number(m[2])}. ${Number(m[3])}.`;
}

/** 남은 날 수 → "오늘"·"D-12"·"3일 지남". 날 수를 모르면 빈 글자 */
export function daysLeftText(d: Pick<DeadlineRef, "days_left">): string {
  const n = d.days_left;
  if (typeof n !== "number" || !Number.isFinite(n)) return "";
  if (n === 0) return "오늘";
  return n > 0 ? `D-${n}` : `${-n}일 지남`;
}

/** 다음 기한 한 줄 — "완료예정일 2027. 3. 1. (D-72)". 없으면 null */
export function nextDeadlineText(p: Pick<ProjectRef, "next_deadline">): string | null {
  const d = p.next_deadline;
  if (!d) return null;
  const left = daysLeftText(d);
  return `${d.label} ${formatDay(d.date)}${left ? ` (${left})` : ""}`;
}

export interface DocStatusView {
  tone: StudioStatus;
  label: string;
}

/** 문서 줄의 상태 칩 — 제안서는 제안서 목록과 같은 표, 작업 문서는 서버가 준 이름(없으면 코드로) */
export function docStatusView(doc: Pick<DocRef, "status" | "status_label" | "source">): DocStatusView | null {
  const status = doc.status ?? "";
  if (!status) return null;
  if (doc.source === "run") {
    const run = { status: status as RunStatus };
    const tone = chipStatus(run);
    const fixed = { writing: "작성 중", reviewing: "검토 중", done: "마무리 완료" }[tone];
    return { tone, label: chipLabel(run) ?? fixed };
  }
  if (status === "done") return { tone: "done", label: doc.status_label || "완료" };
  return { tone: "writing", label: doc.status_label || "작성 중" };
}

/** 단계 진행률(%) — 지금 단계까지를 채운다 (5단계 중 3번째면 60) */
export function stagePercent(steps: readonly StageStep[] | undefined): number {
  if (!steps || steps.length === 0) return 0;
  const at = steps.findIndex((s) => s.state === "current");
  const reached = at >= 0 ? at + 1 : steps.filter((s) => s.state === "done").length;
  return Math.round((reached / steps.length) * 100);
}

/** 과제에 제안서가 있는지 — 동작 버튼의 `when` 등이 쓴다 */
export const hasKind = (p: Pick<ProjectRef, "documents">, kind: string): boolean =>
  (p.documents ?? []).some((d) => d.kind === kind);

/** 단계 칩의 색 — 완료는 민트, 수행은 살구, 그 앞은 연보라 */
export function stageTone(stage: string | undefined): StudioStatus {
  if (stage === "done") return "done";
  if (stage === "running") return "reviewing";
  return "writing";
}
