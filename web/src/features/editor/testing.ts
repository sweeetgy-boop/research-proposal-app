/** 편집 화면 시험이 함께 쓰는 지어낸 문서 */
import type { Block, Cell, EditDoc, Saved } from "./api";

export const para = (id: string, text: string, bold = false): Block => ({ kind: "paragraph", id, runs: [{ text, bold }] });
export const cellOf = (key: string, blocks: Block[], over: Partial<Cell> = {}): Cell => ({
  key, title: `${key} 칸`, group: "1. 묶음", state: "editable", reason: "", shape: "lines", bullet: "○", required: false,
  allow: { blocks: ["paragraph"], bold: true, max_blocks: 200, max_chars: 4000 }, blocks, ...over,
});
export const docOf = (cells: Cell[], over: Partial<EditDoc> = {}): EditDoc => ({
  ref: "r1", kind: "proposal", kind_label: "제안서", title: "지어낸 과제", version: 3, rev: 0, saved_at: "2026-12-30T10:00:00+09:00",
  editable: true, ai: true, reason: "", notices: [], working: null, leftover: [], cells, ...over,
});
export const savedAs = (over: Partial<Saved> = {}): Saved => ({ version: 3, rev: 1, saved: true, late: false, saved_at: "2026-12-30T10:01:00+09:00", rebased: false, id_map: {}, notices: [], ...over });
