/** 과제 폴더 화면의 순수 규칙 — 기한 글자, 날짜 표시, 문서 상태 칩, 단계 진행률. 화면은 이 함수만 부른다. */
import type { DeadlineRef, DocRef, ProjectRef, StageStep } from "@/app/feature";
import type { StudioStatus } from "@/components/ui/status-chip";
import { chipLabel, chipStatus } from "@/features/home/runView";
import type { RunStatus } from "@/api/types";

export const UNTITLED = "제목 미정";
export const UNKNOWN_KIND = "문서";
export const LOCKED_LABEL = "잠김";

/** 잠긴 문서(ADR 0108) — 더 새 버전에서 만든 문서라 지금 버전은 열지 않는다. 과제 응답의 문서 줄과
 *  `GET /v1/projects` 의 `locked_docs`(과제에 달리지 않은 것)에 `locked: true` 로 온다. */
export interface LockedFields {
  locked?: boolean;
  /** 서버가 준 안내 문구 */
  lock_message?: string;
}
export type FolderDoc = DocRef & LockedFields;

export const isLocked = (doc: LockedFields): boolean => doc.locked === true;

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

/** 단계 위치(%) — 지금 단계가 몇 번째인가 (5단계 중 3번째면 60). 앞 단계의 일이 끝났다는 뜻이 아니다 */
export function stagePercent(steps: readonly StageStep[] | undefined): number {
  if (!steps || steps.length === 0) return 0;
  const at = steps.findIndex((s) => s.state === "current");
  const reached = at >= 0 ? at + 1 : steps.filter((s) => s.state === "past").length;
  return Math.round((reached / steps.length) * 100);
}

export const DATE_MIN = "2000-01-01";
export const DATE_MAX = "2100-12-31";
export const DATE_RANGE_NOTE = "2000년부터 2100년 사이의 날짜로 적어 주십시오.";

/** 날짜 칸의 값이 보낼 만한가 — "YYYY-MM-DD" 꼴이고 서버가 받는 범위(2000~2100) 안. 입력 도중의 값
 *  (`0002-12-31` 같은 것)을 서버로 보내지 않게 화면에서 먼저 본다. 규칙의 주인은 서버(도메인)다. */
export function dateInRange(iso: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(iso) && iso >= DATE_MIN && iso <= DATE_MAX;
}


/** 단계 칩의 색 — 완료는 민트, 수행은 살구, 그 앞은 연보라 */
export function stageTone(stage: string | undefined): StudioStatus {
  if (stage === "done") return "done";
  if (stage === "running") return "reviewing";
  return "writing";
}
