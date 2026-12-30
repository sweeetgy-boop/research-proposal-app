/** 편집기(Tiptap) JSON → 중립 문서의 글 블록. 빈 문단은 뺀다(한글 파일에 나가지 않는다). */
import type { JSONContent } from "@tiptap/core";
import type { Run, TextBlock } from "./api";
import { IdLedger } from "./ids";

function runsOf(node: JSONContent): Run[] {
  const out: Run[] = [];
  for (const child of node.content ?? []) {
    if (child.type !== "text" || !child.text) continue;
    const bold = (child.marks ?? []).some((m) => m.type === "bold");
    const last = out[out.length - 1];
    if (last && last.bold === bold) last.text += child.text;
    else out.push({ text: child.text, bold });
  }
  return out;
}

const hasText = (runs: readonly Run[]) => runs.some((r) => r.text.trim() !== "");

/** blanks = 빈 문단도 둔다 — 화면을 새로 그릴 때만. 커서가 있던 빈 줄이 사라지면 이어 친 글이 남의 줄에 붙는다.
 *  newId 는 번호가 없거나 겹친 문단에만 쓴다 — 겹친 것은 나눈 것으로 보고 원래 번호를 `from` 으로 남긴다 */
export function fromTiptap(doc: JSONContent, ledger: IdLedger, newId: () => string, blanks = false): TextBlock[] {
  const out: TextBlock[] = [];
  const seen = new Set<string>();
  const take = (bid: unknown): { id: string; from: string | null } => {
    const mine = typeof bid === "string" && bid ? bid : null;
    const id = mine ? ledger.current(mine) : null;
    if (id && !seen.has(id)) {
      seen.add(id);
      return { id, from: null };
    }
    return { id: newId(), from: id };
  };
  for (const node of doc.content ?? []) {
    if (node.type === "bulletList" || node.type === "orderedList") {
      const items = (node.content ?? []).map((item) => runsOf(item.content?.[0] ?? {})).filter((runs) => blanks || hasText(runs));
      if (items.length) out.push({ kind: "list", id: take(node.attrs?.bid).id, ordered: node.type === "orderedList", items });
      continue;
    }
    const runs = runsOf(node);
    if (!blanks && !hasText(runs)) continue;
    const { id, from } = take(node.attrs?.bid);
    if (node.type === "heading") {
      out.push({ kind: "heading", id, level: Number(node.attrs?.level) || 1, runs });
      continue;
    }
    const split = typeof node.attrs?.from === "string" && !ledger.known(String(node.attrs?.bid)) ? ledger.current(node.attrs.from) : from;
    out.push({ kind: "paragraph", id, runs, ...(split ? { from: split } : {}) });
  }
  return out;
}
