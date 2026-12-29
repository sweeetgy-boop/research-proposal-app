/** 편집기의 노드 — 한글 파일로 나가는 것만 있다: 문단·글자·굵게, 그 칸이 허용하면 제목·목록.
 *  없는 꾸밈(기울임·색·링크 …)은 편집기에 자리가 없어 어떤 길로도 들어오지 못한다. */
import { Extension, Mark, Node, type AnyExtension } from "@tiptap/core";
import { history } from "@tiptap/pm/history";
import type { Allow } from "./api";

/** 문단 번호는 화면(DOM)에 내지 않는다 */
const hidden = { default: null, rendered: false, parseHTML: () => null };
const bid = () => ({ bid: { ...hidden } });

const Text = Node.create({ name: "text", group: "inline" });
const Paragraph = Node.create({
  name: "paragraph",
  priority: 1000,
  group: "block",
  content: "inline*",
  addAttributes: () => ({ ...bid(), from: { ...hidden } }),
  parseHTML: () => [{ tag: "p" }],
  renderHTML: () => ["p", 0],
});
const Heading = Node.create({
  name: "heading",
  group: "block",
  content: "inline*",
  defining: true,
  addAttributes: () => ({ ...bid(), level: { default: 1, rendered: false } }),
  parseHTML: () => [1, 2, 3].map((level) => ({ tag: `h${level + 3}`, attrs: { level } })),
  // 화면의 칸 제목이 h3 이라 그 아래 단계로 그린다
  renderHTML: ({ node }) => [`h${Math.min(3, Number(node.attrs.level)) + 3}`, 0],
});
const list = (name: "bulletList" | "orderedList", tag: "ul" | "ol") =>
  Node.create({ name, group: "block", content: "listItem+", addAttributes: bid, parseHTML: () => [{ tag }], renderHTML: () => [tag, 0] });
const ListItem = Node.create({ name: "listItem", content: "paragraph", defining: true, parseHTML: () => [{ tag: "li" }], renderHTML: () => ["li", 0] });
const Bold = Mark.create({
  name: "bold",
  parseHTML: () => [{ tag: "strong" }, { tag: "b" }],
  renderHTML: () => ["strong", 0],
});
const History = Extension.create({ name: "undoRecord", addProseMirrorPlugins: () => [history({ depth: 1000 })] });

export function extensionsFor(allow: Pick<Allow, "blocks" | "bold">, line: boolean): AnyExtension[] {
  const headings = !line && allow.blocks.includes("heading");
  const lists = !line && allow.blocks.includes("list");
  return [
    Node.create({ name: "doc", topNode: true, content: line ? "paragraph" : "block+" }),
    Paragraph,
    Text,
    History,
    ...(allow.bold ? [Bold] : []),
    ...(headings ? [Heading] : []),
    ...(lists ? [list("bulletList", "ul"), list("orderedList", "ol"), ListItem] : []),
  ];
}
