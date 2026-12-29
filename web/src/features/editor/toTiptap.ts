/** 중립 문서의 글 블록 → 편집기(Tiptap) JSON. 되돌리는 쪽은 `fromTiptap.ts` — 둘은 왕복한다(시험 convert.test.ts).
 *  편집기의 모양을 아는 변환은 이 두 파일뿐이다. 표·선택 칸은 편집기를 쓰지 않는다(TableCell·ChoiceCell). */
import type { JSONContent } from "@tiptap/core";
import type { Allow, Block, Run, TextBlock } from "./api";

export const isText = (b: Block): b is TextBlock => b.kind === "heading" || b.kind === "list" || (b.kind === "paragraph" && !b.locked);

function inline(runs: readonly Run[]): JSONContent[] {
  return runs.filter((r) => r.text).map((r) => ({ type: "text", text: r.text, ...(r.bold ? { marks: [{ type: "bold" }] } : {}) }));
}

export function toNode(b: TextBlock): JSONContent {
  if (b.kind === "heading") return { type: "heading", attrs: { bid: b.id, level: b.level }, content: inline(b.runs) };
  if (b.kind === "list") {
    return {
      type: b.ordered ? "orderedList" : "bulletList",
      attrs: { bid: b.id },
      content: (b.items.length ? b.items : [[]]).map((runs) => ({ type: "listItem", content: [{ type: "paragraph", content: inline(runs) }] })),
    };
  }
  return { type: "paragraph", attrs: { bid: b.id, from: b.from ?? null }, content: inline(b.runs) };
}

/** 칸의 글. 그림과 앱이 덧붙인 글(locked)은 편집기에 넣지 않는다 — 화면이 그 자리에 그려 보인다. 빈 칸은 빈 문단 하나 */
export function toTiptap(blocks: readonly Block[], newId: () => string): JSONContent {
  const content = blocks.filter(isText).map(toNode);
  return { type: "doc", content: content.length ? content : [toNode({ kind: "paragraph", id: newId(), runs: [] })] };
}

/** 그 칸이 받지 않는 모양(굵게·제목·목록·한 줄 칸의 여러 문단)이 저장돼 있으면 **글은 그대로 두고** 모양만 푼다. 그대로 넣으면
 *  편집기가 받지 못해 칸이 비어 보인다 */
export function fitted(blocks: readonly Block[], allow: Pick<Allow, "blocks" | "bold">, line: boolean, newId: () => string): Block[] {
  const plain = (runs: readonly Run[]): Run[] => (allow.bold ? [...runs] : runs.map((r) => ({ ...r, bold: false })));
  const out = blocks.flatMap((b): Block[] => {
    if (!isText(b)) return [b];
    if (b.kind === "list") {
      if (!line && allow.blocks.includes("list")) return [{ ...b, items: b.items.map(plain) }];
      return b.items.map((runs, i) => ({ kind: "paragraph", id: i ? newId() : b.id, runs: plain(runs) }));
    }
    if (b.kind === "heading" && (line || !allow.blocks.includes("heading"))) return [{ kind: "paragraph", id: b.id, runs: plain(b.runs) }];
    return [{ ...b, runs: plain(b.runs) }];
  });
  const texts = out.filter(isText);
  if (!line || texts.length < 2) return out;
  const runs = texts.flatMap((b, i) => (b.kind === "paragraph" ? [...(i ? [{ text: " ", bold: false }] : []), ...b.runs] : []));
  return [{ kind: "paragraph", id: texts[0]!.id, runs }, ...out.filter((b) => !isText(b))];
}
