/** 고른 문단을 AI 로 고치기 — 모양은 `docs/contracts/editor.md` 9절(서버 `domain/models/edit_rewrite.py`).
 *  후보·차이·알림은 모두 서버가 준 것을 그대로 보인다. 화면에서 다시 셈하지 않는다. 저장하지 않는다. */
import { request } from "@/api/client";

/** 편집기의 문단 — `ParagraphBlock` 과 같은 모양 (편집 화면 쪽 파일을 부르지 않으려고 여기에 적는다) */
export interface RewriteParagraph { kind: "paragraph"; id: string; runs: { text: string; bold: boolean }[]; from?: string | null; locked?: boolean }
export interface RewriteAction { key: string; label: string; description: string; instruction: boolean }
export interface RewriteOptions { actions: RewriteAction[]; max_paragraphs: number; max_chars: number; max_instruction_chars: number }
export interface DiffPart { op: "same" | "add" | "del"; text: string }
/** 견주어 볼 자리 — 한쪽에만 있는 말이면 다른 쪽은 빈 글 */
export interface NoticeSpot { before: string; after: string }
/** warn 뜻이 바뀌었을 수 있다 · faint 말이 더해지거나 빠졌거나 결만 다르다 — 단계는 서버가 정한다 */
export type NoticeLevel = "warn" | "faint";
export interface RewriteNotice { code: string; level: NoticeLevel; message: string; items: string[]; spots: NoticeSpot[] }
export interface DroppedSentence { text: string; reason: string; message: string }
export interface PassageChange {
  id: string;
  state: "changed" | "same" | "kept";
  before: string;
  /** 그 자리에 들어갈 문단들 — 첫 문단이 원래 번호를 잇는다 */
  blocks: RewriteParagraph[];
  diff: DiffPart[];
  notices: RewriteNotice[];
  dropped: DroppedSentence[];
}
export interface RewriteResult { cell: string; action: string; status: "ok" | "none" | "failed"; message: string; /** 따르지 않은 요청·부탁과 다른 길이 */ notes: string[]; changes: PassageChange[] }
export interface RewriteBody { base_version: number; base_rev: number; cell: string; blocks: RewriteParagraph[]; action: string; instruction: string }

export const rewriteOptionsKey = ["editor", "ai", "actions"] as const;
export const rewriteOptions = () => request<RewriteOptions>("/v1/editor/ai/actions");
/** 로그인이 풀려도(401) 세션을 지우지 않는다 — 편집 화면이 쥔 글이 사라지지 않게 (자동 저장과 같다) */
export const rewritePassage = (ref: string, body: RewriteBody, signal?: AbortSignal) =>
  request<RewriteResult>(`/v1/editor/${encodeURIComponent(ref)}/ai/rewrite`, { method: "POST", body, signal, keepSessionOn401: true });

export const paragraphText = (b: RewriteParagraph) => b.runs.map((r) => r.text).join("");
