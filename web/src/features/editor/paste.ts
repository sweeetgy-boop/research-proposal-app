/** 붙여 넣은 글 → 그 칸에 둘 수 있는 블록. 허용하지 않은 꾸밈은 깎고 **무엇을 뺐는지** 돌려준다 (계약 3절).
 *  HTML 은 화면에 붙이지 않는다 — 분리된 문서로 읽어 글자와 굵게만 옮긴다(그림·스크립트는 읽지도 않는다). */
import type { Allow, Run, TextBlock } from "./api";

export interface Pasted { blocks: TextBlock[]; removed: string[] }

const BLOCKS = new Set(["P", "DIV", "LI", "UL", "OL", "TABLE", "THEAD", "TBODY", "TFOOT", "TR", "H1", "H2", "H3", "H4", "H5", "H6", "BLOCKQUOTE", "PRE", "SECTION", "ARTICLE", "HEADER", "FOOTER", "FIGURE", "FIGCAPTION", "DL", "DT", "DD", "HR", "BODY"]);
const SKIP = new Set(["STYLE", "SCRIPT", "HEAD", "META", "TITLE", "LINK", "TEMPLATE", "NOSCRIPT"]);
const PICTURES = new Set(["IMG", "PICTURE", "SVG", "VIDEO", "CANVAS", "OBJECT", "IFRAME"]);
const TAG_MARKS: Record<string, string> = { I: "기울임", EM: "기울임", U: "밑줄", INS: "밑줄", S: "취소선", DEL: "취소선", STRIKE: "취소선", SUP: "위·아래 첨자", SUB: "위·아래 첨자" };

interface Line { type: "paragraph" | "heading" | "item"; level: number; ordered: boolean; list: number; runs: Run[] }

const decl = (style: string, name: string): string => new RegExp(`(?:^|;)\\s*${name}\\s*:\\s*([^;]+)`, "i").exec(style)?.[1]?.trim().toLowerCase() ?? "";

function weight(el: Element, style: string, inherited: boolean): boolean {
  const w = decl(style, "font-weight");
  if (w) return w.startsWith("bold") || Number.parseInt(w, 10) >= 600;
  return inherited || el.tagName === "B" || el.tagName === "STRONG";
}

function styleMarks(style: string, removed: Set<string>): void {
  if (/italic|oblique/.test(decl(style, "font-style"))) removed.add("기울임");
  const line = decl(style, "text-decoration") + decl(style, "text-decoration-line");
  if (line.includes("underline")) removed.add("밑줄");
  if (line.includes("line-through")) removed.add("취소선");
  if (decl(style, "color") || decl(style, "background-color") || decl(style, "font-family") || decl(style, "font-size")) removed.add("글꼴·글자 색");
}

/** 그 글에서 보이지 않던 것 — 옮기지 않는다 */
const hiddenBy = (el: Element, style: string): boolean =>
  el.hasAttribute("hidden") || decl(style, "display").startsWith("none") || decl(style, "visibility").startsWith("hidden") || decl(style, "mso-hide").startsWith("all");
const zero = (size: string): boolean => /^0(\.0+)?(px|pt|em|rem|%)?$/.test(size);

/** 이웃한 같은 꾸밈을 합치고 앞뒤 빈칸을 뗀다 */
function tidy(runs: readonly Run[]): Run[] {
  const out: Run[] = [];
  for (const r of runs) {
    const last = out[out.length - 1];
    let text = r.text.replace(/[\t\n\r ]+/g, " ");
    if ((!last || last.text.endsWith(" ")) && text.startsWith(" ")) text = text.slice(1);
    if (!text) continue;
    if (last && last.bold === r.bold) last.text += text;
    else out.push({ text, bold: r.bold });
  }
  const last = out[out.length - 1];
  if (last) last.text = last.text.trimEnd();
  return out.filter((r) => r.text);
}

function readHtml(html: string, removed: Set<string>): Line[] {
  const body = new DOMParser().parseFromString(html, "text/html").body;
  const lines: Line[] = [];
  let open: Line | null = null;
  let lists = 0;
  const wordLists = new Map<string, number>();
  const start = (as: Partial<Line> = {}) => {
    open = { type: "paragraph", level: 1, ordered: false, list: 0, runs: [], ...as };
    lines.push(open);
  };
  /** tiny = 글자 크기 0 (안쪽 요소가 크기를 다시 주면 보인다) */
  const walk = (node: Node, bold: boolean, as: Partial<Line>, tiny = false): void => {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.nodeValue ?? "";
      if (tiny) {
        if (text.trim()) removed.add("숨은 글");
        return;
      }
      if (!open && !text.trim()) return;
      if (!open) start(as);
      open!.runs.push({ text, bold });
      return;
    }
    if (!(node instanceof Element)) return;
    const tag = node.tagName.toUpperCase();
    if (SKIP.has(tag)) return;
    if (PICTURES.has(tag)) return void removed.add("그림");
    if (tag === "BR") return void (open = null);
    const style = node.getAttribute("style") ?? "";
    if (hiddenBy(node, style)) {
      if (node.textContent?.trim()) removed.add("숨은 글");
      return;
    }
    const list = decl(style, "mso-list");
    if (list === "ignore") return; // 워드가 글자로 그려 둔 머리표("l", "1.")
    styleMarks(style, removed);
    const size = decl(style, "font-size");
    const small = size ? zero(size) : tiny;
    if (TAG_MARKS[tag]) removed.add(TAG_MARKS[tag]);
    if (tag === "A" && node.hasAttribute("href")) removed.add("링크");
    const thick = weight(node, style, bold);
    let inner = as;
    if (/^l\d+/.test(list)) {
      const name = list.split(/\s/)[0]!;
      if (!wordLists.has(name)) wordLists.set(name, ++lists);
      inner = { type: "item", ordered: false, list: wordLists.get(name)! };
    } else if (/^H[1-6]$/.test(tag)) inner = { type: "heading", level: Math.min(3, Number(tag[1])) };
    else if (tag === "UL" || tag === "OL") inner = { type: "item", ordered: tag === "OL", list: ++lists };
    else if (tag === "TABLE") {
      removed.add("표");
      inner = {};
    }
    const block = BLOCKS.has(tag);
    // 표의 줄은 한 문단 — 칸 사이는 빈칸 하나 (칸 안의 문단 나눔도 빈칸으로)
    if (tag === "TR") {
      open = null;
      const from = lines.length;
      for (const td of Array.from(node.children)) {
        walk(td, thick || td.tagName === "TH", {}, small);
        open = null;
      }
      const runs = lines.splice(from).flatMap((l) => [{ text: " ", bold: false }, ...l.runs]);
      lines.push({ type: "paragraph", level: 1, ordered: false, list: 0, runs });
      return;
    }
    if (block) open = null;
    for (const child of Array.from(node.childNodes)) walk(child, thick, inner, small);
    if (block) open = null;
  };
  walk(body, false, {});
  return lines;
}

function readText(text: string): Line[] {
  return text.split(/\r\n|\r|\n/).map((line) => ({ type: "paragraph", level: 1, ordered: false, list: 0, runs: [{ text: line, bold: false }] }));
}

/** html 이 있으면 그것을, 없으면 글자만. `line` = 한 줄 칸(모두 한 문단으로 잇는다) */
export function readPasted(html: string, text: string, allow: Pick<Allow, "blocks" | "bold">, line: boolean, newId: () => string): Pasted {
  const removed = new Set<string>();
  const lines = (html.trim() ? readHtml(html, removed) : readText(text)).map((l) => ({ ...l, runs: tidy(l.runs) })).filter((l) => l.runs.length);
  if (!allow.bold) {
    if (lines.some((l) => l.runs.some((r) => r.bold))) removed.add("굵은 글씨");
    for (const l of lines) l.runs = tidy(l.runs.map((r) => ({ ...r, bold: false })));
  }
  const headings = !line && allow.blocks.includes("heading");
  const listsOk = !line && allow.blocks.includes("list");
  if (!headings && lines.some((l) => l.type === "heading")) removed.add("제목");
  if (!listsOk && lines.some((l) => l.type === "item")) removed.add("목록");
  if (line) {
    const runs = tidy(lines.flatMap((l, i) => (i ? [{ text: " ", bold: false }, ...l.runs] : l.runs)));
    return { blocks: runs.length ? [{ kind: "paragraph", id: newId(), runs }] : [], removed: [...removed] };
  }
  const blocks: TextBlock[] = [];
  let list = 0;
  for (const l of lines) {
    const last = blocks[blocks.length - 1];
    if (l.type === "item" && listsOk) {
      if (last?.kind === "list" && list === l.list) last.items.push(l.runs);
      else blocks.push({ kind: "list", id: newId(), ordered: l.ordered, items: [l.runs] });
      list = l.list;
    } else if (l.type === "heading" && headings) blocks.push({ kind: "heading", id: newId(), level: l.level, runs: l.runs });
    else blocks.push({ kind: "paragraph", id: newId(), runs: l.runs });
  }
  return { blocks, removed: [...removed] };
}

export const removedMessage = (removed: readonly string[]): string =>
  `붙여 넣은 글에서 한글 파일로 나가지 않는 꾸밈을 뺐습니다: ${removed.join(", ")}`;
