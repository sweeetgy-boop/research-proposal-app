/** 공유와 의견 화면의 순수 규칙 (ADR 0103). 권한은 서버가 정하고(`can`·`can_edit`) 화면은 그대로 따른다 — 여기서는
 *  묶기·글자만 만든다. */
import { openDocs } from "@/lib/lockedDoc";
import type { DocRef, ProjectRef } from "@/app/feature";
import type { ProjectShareSummary, ShareCommentRow, ShareItem, ShareLevel } from "./api";

export const RECEIVED_PATH = "/shares/received";
export const docPath = (docId: string) => `/shares/docs/${docId}`;
export const WHOLE_KEY = "whole";

export const LEVEL_OPTIONS: { value: ShareLevel; label: string }[] = [
  { value: "view", label: "보기만" },
  { value: "comment", label: "의견 쓰기" },
];

export const PANEL_TITLE = "문서 공유와 의견";
export const PANEL_NOTE = "작업 문서를 사번 계정 동료에게 '보기만' 또는 '의견 쓰기'로 공유합니다. 받은 사람은 본문을 고칠 수 없습니다.";
export const NO_DOCS_NOTE = "공유할 작업 문서가 아직 없습니다. 제안서는 아직 공유할 수 없습니다.";
export const OWNER_NOTE = "내가 만든 문서입니다. 공유한 사람과 받은 의견을 여기서 관리합니다 — 본문은 문서 화면에서 고칩니다.";
export const ADMIN_NOTE = "관리자 보기입니다. 공유와 의견은 읽기만 합니다.";
export const READ_ONLY_NOTE = "공유받은 문서입니다. 본문은 고칠 수 없습니다.";
export const STAFF_NO_NOTE = "받는 사람의 사번을 넣습니다. 사번은 저장되지 않고 화면에도 남지 않습니다 — 목록에는 '직원 1'처럼 보입니다.";
export const MEMO_NOTE = "나만 보는 이름입니다(받는 사람에게는 보이지 않습니다).";

/** 과제 폴더의 작업 문서(제안서 제외) — 최근에 고친 것이 앞. 잠긴 문서(ADR 0108)는 뺀다 — 공유·의견을
 *  열 수 없다(서버가 409 로 막는다) */
export function workDocs(project: Pick<ProjectRef, "documents">): DocRef[] {
  return openDocs(project.documents)
    .filter((d) => d.source === "doc")
    .slice()
    .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""));
}

/** 과제 응답의 `shares` 칸(서버가 더함)에서 그 문서의 건수 — 칸이 없거나 모양이 다르면 0 */
export function summaryOf(project: ProjectRef, docId: string): { shares: number; open_comments: number } {
  const raw = project.shares as ProjectShareSummary | null | undefined;
  const row = raw && typeof raw === "object" ? raw[docId] : undefined;
  return {
    shares: typeof row?.shares === "number" ? row.shares : 0,
    open_comments: typeof row?.open_comments === "number" ? row.open_comments : 0,
  };
}

/** "공유 2명 · 열린 의견 1건" — 둘 다 0 이면 "공유하지 않음" */
export function summaryText(s: { shares: number; open_comments: number }): string {
  if (s.shares === 0 && s.open_comments === 0) return "공유하지 않음";
  const parts = [`공유 ${s.shares}명`];
  if (s.open_comments > 0) parts.push(`열린 의견 ${s.open_comments}건`);
  return parts.join(" · ");
}

/** 항목마다 의견을 묶는다 — 지금 본문에 없는 항목에 달린 의견은 "문서 전체"로 모은다 */
export function commentsByItem(items: readonly ShareItem[], comments: readonly ShareCommentRow[]): Map<string, ShareCommentRow[]> {
  const known = new Set(items.map((i) => i.key));
  const out = new Map<string, ShareCommentRow[]>(items.map((i) => [i.key, []]));
  for (const c of comments) {
    const key = known.has(c.item_key) ? c.item_key : WHOLE_KEY;
    if (!out.has(key)) out.set(key, []);
    out.get(key)!.push(c);
  }
  return out;
}

/** 본문 항목을 나눈다 — 글이 있거나 의견이 달린 항목(펼쳐 보임)과 비어 있는 항목(접어 둠). "문서 전체"는 늘 펼쳐 보임 쪽 끝 */
export function splitItems(items: readonly ShareItem[], grouped: Map<string, ShareCommentRow[]>): { shown: ShareItem[]; empty: ShareItem[] } {
  const shown: ShareItem[] = [];
  const empty: ShareItem[] = [];
  for (const item of items) {
    if (item.key === WHOLE_KEY || item.text.trim() || (grouped.get(item.key)?.length ?? 0) > 0) shown.push(item);
    else empty.push(item);
  }
  return { shown, empty };
}

/** 의견 글이 보낼 만한가 — 빈칸뿐이면 안 되고 상한 이하(서버가 다시 본다) */
export function commentProblem(text: string, max: number): string | null {
  if (!text.trim()) return "의견을 적어 주십시오.";
  if (text.trim().length > max) return `의견은 ${max}자 이하로 적어 주십시오.`;
  return null;
}

/** 열린 의견 수 */
export const openCount = (comments: readonly ShareCommentRow[]) => comments.filter((c) => !c.resolved).length;
