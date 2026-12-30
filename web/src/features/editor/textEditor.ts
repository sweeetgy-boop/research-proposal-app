/** 글 칸 하나의 편집기 — Tiptap 을 만들고 `CellHandle` 로 감싼다. React 는 이 안을 그리지 않는다: 저장·상태가 바뀌어
 *  화면이 다시 그려져도 편집기의 글과 커서, 조합 중인 한글은 건드리지 않는다. */
import { Editor } from "@tiptap/core";
import { baseKeymap, toggleMark } from "@tiptap/pm/commands";
import { closeHistory, redo, undo, undoDepth } from "@tiptap/pm/history";
import { Fragment, Node as PMNode, Slice } from "@tiptap/pm/model";
import { liftListItem, splitListItem, wrapInList } from "@tiptap/pm/schema-list";
import { Plugin, PluginKey, Selection, TextSelection, type EditorState, type Transaction } from "@tiptap/pm/state";
import { Decoration, DecorationSet, type EditorView } from "@tiptap/pm/view";
import { pictureKey, type Block, type Cell, type Pictures, type TextBlock } from "./api";
import { GONE, type CellHandle, type Desk, type Marks } from "./desk";
import { fromTiptap } from "./fromTiptap";
import { readPasted, removedMessage } from "./paste";
import type { Passage, Replacement } from "./passage";
import { extensionsFor } from "./schema";
import { fitted, toNode, toTiptap } from "./toTiptap";

/** 알림에 실려 오는 저장된 글의 상한 — 이보다 긴 문단은 앞부분만 안다 (계약 3절) */
const NOTICE_CHARS = 200;
/** 저장 응답 때문에 앱이 바꾼 것(굵게 풀기·지운 글자) — 사람의 고침으로 세지 않고 실행 취소에도 넣지 않는다 */
const BY_APP = "editor/by-app";
const isMac = /Mac|iPhone|iPad/.test(navigator.userAgent);
const mod = (e: KeyboardEvent) => (isMac ? e.metaKey && !e.ctrlKey : e.ctrlKey && !e.metaKey) && !e.altKey;
const BLOCKED_KEYS: Record<string, string> = { KeyI: "기울임", KeyU: "밑줄" };
const BLOCKED_INPUT: Record<string, string> = {
  formatItalic: "기울임", formatUnderline: "밑줄", formatStrikeThrough: "취소선", formatSuperscript: "위·아래 첨자", formatSubscript: "위·아래 첨자",
  formatFontColor: "글자 색", formatBackColor: "글자 색", formatFontName: "글꼴", formatJustifyCenter: "정렬", formatJustifyLeft: "정렬", formatJustifyRight: "정렬",
  formatJustifyFull: "정렬", formatIndent: "들여쓰기", formatOutdent: "들여쓰기", insertLink: "링크", insertHorizontalRule: "가로줄",
  insertOrderedList: "목록", insertUnorderedList: "목록",
};
const blockedMessage = (what: string) => `${what}은(는) 한글 파일로 나가지 않아 쓸 수 없습니다.`;
const squeeze = (s: string) => s.replace(/\s+/g, " ").trim();

function picture(block: Extract<Block, { kind: "figure" }>, pictures: Pictures): HTMLElement {
  const known = pictures.get(pictureKey(block));
  const box = document.createElement("figure");
  box.className = "ed-picture";
  box.contentEditable = "false";
  box.dataset.testid = "ed-picture";
  const row = document.createElement("div");
  row.className = "ed-picture-row";
  const caption = known?.caption || block.caption;
  for (const url of known?.urls ?? []) {
    const img = document.createElement("img");
    img.src = url;
    img.alt = caption || (block.source === "photo" ? "사진" : "그림");
    img.draggable = false;
    img.addEventListener("error", () => img.remove());
    row.append(img);
  }
  const line = document.createElement("figcaption");
  line.textContent = `${caption || (block.source === "photo" ? "사진" : "그림")} — 보기만`;
  box.append(row, line);
  return box;
}

function appended(text: string, bullet: string): HTMLElement {
  const p = document.createElement("p");
  p.className = "ed-appended";
  p.contentEditable = "false";
  p.textContent = `${bullet ? `${bullet} ` : ""}${text} (앱이 붙인 글 — 보기만)`;
  return p;
}

/** 그림·사진·앱이 붙인 글은 편집기의 글이 아니라 곁에 그려 둔 것이다 — 지울 수도 고칠 수도 없고 저장에도 들어가지 않는다.
 *  자리는 "어느 문단 뒤" 로 기억하고, 그 문단이 없어지면 칸 끝으로 간다. */
function besideText(cell: Cell, pictures: Pictures): Plugin | null {
  const items: { after: string | null; key: string; dom: () => HTMLElement }[] = [];
  let after: string | null = ""; // "" = 첫 문단 앞, null = 칸 끝
  for (const b of cell.blocks) {
    if (b.kind === "paragraph" && b.locked) items.push({ after: null, key: b.id, dom: () => appended(b.runs.map((r) => r.text).join(""), cell.bullet ?? "") });
    else if (b.kind === "figure") items.push({ after: b.source === "photo" ? after : null, key: b.id, dom: () => picture(b, pictures) });
    else after = b.id;
  }
  if (!items.length) return null;
  const draw = (doc: PMNode): DecorationSet => {
    const ends = new Map<string, number>();
    doc.forEach((node, offset) => {
      const id = node.attrs.bid as string | null;
      if (id && !ends.has(id)) ends.set(id, offset + node.nodeSize);
    });
    return DecorationSet.create(
      doc,
      items.map((it) => {
        const at = it.after === "" ? 0 : it.after === null ? doc.content.size : (ends.get(it.after) ?? doc.content.size);
        return Decoration.widget(at, it.dom, { key: it.key, side: at === 0 ? -1 : 1, ignoreSelection: true });
      }),
    );
  };
  const key = new PluginKey<DecorationSet>("beside-text");
  return new Plugin<DecorationSet>({
    key,
    state: { init: (_, state) => draw(state.doc), apply: (tr, old) => (tr.docChanged ? draw(tr.doc) : old) },
    props: { decorations: (state) => key.getState(state) },
  });
}

/** 문단 뒤의 출처 번호 — 편집기의 글이 아니라 문단에 달아 보이는 표시다(모양은 editor.css). 지울 수도 고칠 수도 없고 저장에도
 *  들어가지 않는다. 나눈 문단의 표시는 저장한 뒤 서버가 정한 대로 보인다. blanks = 채워야 할 빈 문단 — 비어 있어도 표시를 보인다. */
const markKey = new PluginKey<{ marks: ReadonlyMap<string, string>; deco: DecorationSet }>("source-marks");
function sourceMarks(first: ReadonlyMap<string, string>, desk: Desk, blanks: ReadonlySet<string>): Plugin {
  const draw = (doc: PMNode, marks: ReadonlyMap<string, string>): DecorationSet => {
    const out: Decoration[] = [];
    doc.forEach((node, pos) => {
      const id = node.attrs.bid as string | null;
      const mark = id && (node.content.size || blanks.has(id)) ? (marks.get(id) ?? marks.get(desk.ids.current(id))) : "";
      if (mark) out.push(Decoration.node(pos, pos + node.nodeSize, { "data-mark": mark }));
    });
    return DecorationSet.create(doc, out);
  };
  return new Plugin({
    key: markKey,
    state: {
      init: (_, state) => ({ marks: first, deco: draw(state.doc, first) }),
      apply: (tr, old) => {
        const marks = (tr.getMeta(markKey) as ReadonlyMap<string, string> | undefined) ?? old.marks;
        return tr.docChanged || marks !== old.marks ? { marks, deco: draw(tr.doc, marks) } : old;
      },
    },
    props: { decorations: (state) => markKey.getState(state)?.deco },
  });
}

/** 번호 없는 문단(모두 지우고 새로 쓴 것)과 같은 번호가 둘인 문단(브라우저가 스스로 나눈 것)에 번호를 준다. 번호가 바뀐 문단은
 *  다시 그려지므로 **한글을 조합하는 동안에는 하지 않고** 다음 변경 때 한다. */
function numbering(desk: Desk, composing: () => boolean): Plugin {
  return new Plugin({
    appendTransaction: (trs, _old, state) => {
      if (composing() || !trs.some((t) => t.docChanged)) return null;
      const seen = new Set<string>();
      const tr = state.tr;
      state.doc.forEach((node, pos) => {
        const mine = node.attrs.bid as string | null;
        if (mine && !seen.has(mine)) return void seen.add(mine);
        const next = desk.newId();
        seen.add(next);
        tr.setNodeMarkup(pos, null, { ...node.attrs, bid: next, ...(node.type.name === "paragraph" ? { from: mine } : {}) }, node.marks);
      });
      return tr.docChanged ? tr : null;
    },
  });
}

/** Enter — 문단을 나눈다. 앞 조각이 원래 번호를 갖고 뒤 조각은 새 번호 + `from`(근거를 이어받게). 맨 앞에서 나누면 글이 있는
 *  쪽이 원래 번호를 지킨다. */
function splitParagraph(state: EditorState, desk: Desk): Transaction | null {
  if (!(state.selection instanceof TextSelection)) return null;
  const tr = state.tr;
  if (!state.selection.empty) tr.deleteSelection();
  const at = tr.selection.$from;
  if (!at.parent.isTextblock) return null;
  const { parent } = at;
  const paragraph = state.schema.nodes.paragraph!;
  const atStart = at.parentOffset === 0 && parent.content.size > 0;
  const atEnd = at.parentOffset === parent.content.size;
  const marks = state.storedMarks ?? at.marks();
  if (atStart) {
    const before = at.before();
    tr.split(at.pos, 1, [{ type: parent.type, attrs: parent.attrs }]);
    tr.setNodeMarkup(before, paragraph, { bid: desk.newId(), from: null });
  } else {
    const mine = parent.attrs.bid as string | null;
    const root = !mine || (mine.startsWith("n:") && !desk.ids.known(mine)) ? (parent.attrs.from as string | null) : mine;
    tr.split(at.pos, 1, [{ type: paragraph, attrs: { bid: desk.newId(), from: atEnd ? null : (root ?? null) } }]);
  }
  return tr.ensureMarks(marks).scrollIntoView();
}

export function createTextCell(host: HTMLElement, cell: Cell, desk: Desk, pictures: Pictures, labels: { labelledBy: string; describedBy: string }, onEmpty: (empty: boolean) => void): CellHandle & { destroy(): void } {
  const line = cell.shape === "line";
  const allow = cell.allow;
  const beside = besideText(cell, pictures);

  const insert = (view: EditorView, html: string, text: string, at?: number): void => {
    const { blocks, removed } = readPasted(html, text, allow, line, desk.newId);
    if (removed.length) desk.say(removedMessage(removed));
    if (!blocks.length) return;
    const { state } = view;
    const nodes = blocks.map((b) => PMNode.fromJSON(state.schema, toNode(b)));
    const tr = state.tr;
    if (at !== undefined) tr.setSelection(Selection.near(tr.doc.resolve(at)));
    // 앞뒤 문단과 이어 붙는다 — 마지막 조각은 뒤에 남은 원래 글과 합쳐지므로 그 번호를 가리킨다
    const here = tr.selection.$to.parent;
    const last = nodes[nodes.length - 1]!;
    if (nodes.length > 1 && last.type.name === "paragraph" && tr.selection.$to.parentOffset < here.content.size) {
      nodes[nodes.length - 1] = last.type.create({ ...last.attrs, from: here.attrs.bid as string | null }, last.content);
    }
    const flat = (n: PMNode) => (n.isTextblock ? 1 : 0);
    tr.replaceSelection(new Slice(Fragment.from(nodes), flat(nodes[0]!), flat(nodes[nodes.length - 1]!)));
    view.dispatch(tr.scrollIntoView().setMeta("paste", true));
  };

  const editor = new Editor({
    element: host,
    injectCSS: false, // CSP style-src 'self' — 필요한 모양은 editor.css 에 있다
    enableInputRules: false,
    enablePasteRules: false,
    extensions: extensionsFor(allow, line),
    content: toTiptap(fitted(cell.blocks, allow, line, desk.newId), desk.newId),
    // 그래도 받지 못하는 내용이면 빈 칸으로 열지 않고 멈춘다 — 빈 칸이 저장돼 글을 지우지 않게
    enableContentCheck: true,
    onContentError: ({ error }) => {
      throw error;
    },
    coreExtensionOptions: { clipboardTextSerializer: { blockSeparator: "\n" } },
    editorProps: {
      attributes: {
        class: "ed-text",
        role: "textbox",
        "aria-multiline": line ? "false" : "true",
        "aria-labelledby": labels.labelledBy,
        "aria-describedby": labels.describedBy,
        ...(cell.required ? { "aria-required": "true" } : {}),
        lang: "ko",
        spellcheck: "false",
      },
      handlePaste: (view, event) => {
        const data = event.clipboardData;
        if (!data) return false;
        const [html, text] = [data.getData("text/html"), data.getData("text/plain")];
        if (!html && !text && data.files.length) desk.say("그림은 여기에 붙여 넣을 수 없습니다. 그림·사진은 직접 수정 화면에서 넣습니다.");
        insert(view, html, text);
        return true;
      },
      handleDrop: (view, event, _slice, moved) => {
        if (moved) return false;
        const at = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos;
        const data = event.dataTransfer;
        if (data && !data.files.length) insert(view, data.getData("text/html"), data.getData("text/plain"), at);
        else desk.say("파일은 여기에 놓을 수 없습니다.");
        event.preventDefault();
        return true;
      },
      handleDOMEvents: {
        beforeinput: (view, event) => {
          const type = event.inputType;
          if (type === "historyUndo" || type === "historyRedo") {
            event.preventDefault();
            // 사파리는 다른 입력 칸에서 누른 실행 취소도 여기로 보낸다 — 커서가 이 칸에 있을 때만 문서의 것이다
            if (!view.hasFocus()) return true;
            if (type === "historyUndo") desk.undo();
            else desk.redo();
            return true;
          }
          if (type === "formatBold") {
            event.preventDefault();
            bold(view);
            return true;
          }
          const what = BLOCKED_INPUT[type] ?? (type.startsWith("format") ? "이 꾸밈" : null);
          if (!what) return false;
          event.preventDefault();
          desk.say(blockedMessage(what));
          return true;
        },
      },
      handleKeyDown: (view, event) => {
        if (event.key === "Enter" && !event.ctrlKey && !event.metaKey && !event.altKey) {
          if (line) {
            desk.step(cell.key, 1);
            return true;
          }
          return enter(view);
        }
        if (mod(event)) {
          if (event.code === "KeyB" && !event.shiftKey) {
            bold(view);
            return true;
          }
          const what = BLOCKED_KEYS[event.code];
          if (what && !event.shiftKey) {
            desk.say(blockedMessage(what));
            return true;
          }
          return false;
        }
        if (event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return false;
        // 칸의 첫 줄에서 ↑, 마지막 줄에서 ↓ — 이웃한 칸으로 (문서를 읽듯이)
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          const down = event.key === "ArrowDown";
          const { selection, doc } = view.state;
          const edge = down ? selection.$head.after(1) === doc.content.size : selection.$head.before(1) === 0;
          return edge && view.endOfTextblock(down ? "down" : "up") && desk.step(cell.key, down ? 1 : -1);
        }
        return false;
      },
    },
    onTransaction: ({ editor: e, transaction }) => {
      if (transaction.docChanged) onEmpty(isEmpty(e.state.doc));
      if (transaction.docChanged && !transaction.getMeta(BY_APP)) desk.changed(cell.key);
      if (transaction.docChanged || transaction.selectionSet || transaction.storedMarksSet) desk.moved();
    },
    onFocus: () => desk.entered(cell.key),
  });
  const view = editor.view;
  editor.registerPlugin(numbering(desk, () => view.composing));
  if (beside) editor.registerPlugin(beside);
  const marks = new Map(cell.blocks.flatMap((b) => (b.kind === "paragraph" && b.mark ? [[b.id, b.mark] as const] : [])));
  const blanks = new Set(cell.blocks.flatMap((b) => (b.kind === "paragraph" && b.mark && !b.runs.some((r) => r.text) ? [b.id] : [])));
  if (desk.cited) editor.registerPlugin(sourceMarks(marks, desk, blanks));
  onEmpty(isEmpty(editor.state.doc));

  // 실행 취소 순서 — 편집기 기록에 새 묶음이 생길 때마다 문서 전체 순서에 한 줄
  let depth = undoDepth(editor.state);
  let travelling = false;
  editor.on("transaction", () => {
    const now = undoDepth(editor.state);
    if (now > depth && !travelling) desk.recorded(cell.key);
    depth = now;
  });
  const travel = (go: typeof undo) => {
    travelling = true;
    go(editor.state, view.dispatch);
    travelling = false;
  };

  function enter(v: EditorView): boolean {
    const item = v.state.schema.nodes.listItem;
    if (item && v.state.selection.$from.node(-1)?.type === item) {
      if (v.state.selection.$from.parent.content.size === 0) return liftListItem(item)(v.state, v.dispatch);
      return splitListItem(item)(v.state, v.dispatch);
    }
    const tr = splitParagraph(v.state, desk);
    if (tr) v.dispatch(tr);
    return tr !== null || baseKeymap.Enter!(v.state, v.dispatch);
  }
  function bold(v: EditorView): void {
    const type = v.state.schema.marks.bold;
    if (!type) desk.say("이 칸의 굵은 글씨는 한글 파일로 나가지 않아 쓸 수 없습니다.");
    else toggleMark(type)(v.state, v.dispatch);
  }

  return {
    key: cell.key,
    read: (blanks) => fromTiptap(editor.getJSON(), desk.ids, desk.newId, blanks),
    undo: () => travel(undo),
    redo: () => travel(redo),
    focus: (where) => {
      view.dispatch(view.state.tr.setSelection(where === "end" ? Selection.atEnd(view.state.doc) : where === "start" ? Selection.atStart(view.state.doc) : view.state.selection).scrollIntoView());
      view.focus();
    },
    spot: () => {
      const { from, to } = view.state.selection;
      return view.hasFocus() ? { from, to, bold: boldHere(view.state) } : null;
    },
    land: ({ from, to, bold: on }) => {
      const { doc, tr } = view.state;
      const at = (pos: number) => doc.resolve(Math.min(pos, doc.content.size));
      view.dispatch(tr.setSelection(TextSelection.between(at(from), at(to))));
      // 굵게를 켜 두고 아직 치지 않은 자리 — 이어 친 글도 굵게
      if (view.state.selection.empty && on !== undefined && on !== boldHere(view.state)) bold(view);
      view.focus();
    },
    goTo: (block) => {
      let found: number | null = null;
      view.state.doc.forEach((node, pos) => {
        const id = node.attrs.bid as string | null;
        if (id && (id === block || desk.ids.current(id) === block)) found = pos + node.nodeSize - 1;
      });
      if (found === null) return false;
      view.dispatch(view.state.tr.setSelection(Selection.near(view.state.doc.resolve(found), -1)));
      view.focus();
      return true;
    },
    lock: (locked) => {
      if (editor.isEditable === locked) editor.setEditable(!locked, false);
    },
    marks: (): Marks => {
      const type = view.state.schema.marks.bold;
      const nodes = view.state.schema.nodes;
      return { canBold: !!type, bold: boldHere(view.state), headings: !!nodes.heading, lists: !!nodes.bulletList };
    },
    bold: () => bold(view),
    block: (to) => {
      const { schema } = view.state;
      if (to === "list" && schema.nodes.bulletList) {
        const item = schema.nodes.listItem!;
        if (!liftListItem(item)(view.state, view.dispatch)) wrapInList(schema.nodes.bulletList, { bid: desk.newId() })(view.state, view.dispatch);
      } else if (to === "heading" && schema.nodes.heading) {
        const { parent, depth: d } = view.state.selection.$from;
        const next = parent.type === schema.nodes.heading ? schema.nodes.paragraph! : schema.nodes.heading;
        view.dispatch(view.state.tr.setNodeMarkup(view.state.selection.$from.before(d), next, { bid: parent.attrs.bid as string | null }));
      }
    },
    dropBold: (block, phrase, repeated) => {
      const type = view.state.schema.marks.bold;
      if (!type) return false;
      const tr = view.state.tr;
      view.state.doc.descendants((node, pos) => {
        if (!node.isTextblock) return true;
        const id = node.attrs.bid as string | null;
        if (!id || (id !== block && desk.ids.current(id) !== block)) return false;
        let before = "";
        let run: { text: string; from: number; before: string } | null = null;
        const close = (end: number) => {
          if (!run) return;
          const text = squeeze(run.text);
          const same = text === phrase || (phrase.length >= 200 && text.startsWith(phrase));
          if (same && (!repeated || squeeze(run.before).includes(phrase))) tr.removeMark(run.from, end, type);
          run = null;
        };
        node.forEach((child, offset) => {
          const from = pos + 1 + offset;
          if (type.isInSet(child.marks)) run = run ? { ...run, text: run.text + (child.text ?? "") } : { text: child.text ?? "", from, before };
          else close(from);
          before += child.text ?? "";
        });
        close(pos + 1 + node.content.size);
        return false;
      });
      if (!tr.docChanged) return false;
      view.dispatch(tr.setMeta(BY_APP, true).setMeta("addToHistory", false));
      return true;
    },
    clean: (block, sent, stored) => {
      const tr = view.state.tr;
      view.state.doc.forEach((node, pos) => {
        const id = node.attrs.bid as string | null;
        if (!id || !node.isTextblock || desk.ids.current(id) !== block || node.textContent !== sent) return;
        const gone = missing(sent, stored, stored.length >= NOTICE_CHARS);
        for (const [from, to] of (gone ?? []).reverse()) tr.delete(pos + 1 + from, pos + 1 + to);
      });
      if (tr.docChanged) view.dispatch(tr.setMeta(BY_APP, true).setMeta("addToHistory", false));
    },
    passage: (): Passage | null => {
      const { from, to } = view.state.selection;
      const ids = new Set<string>();
      view.state.doc.nodesBetween(from, to, (node, _pos, parent) => {
        if (parent === view.state.doc && node.attrs.bid) ids.add(desk.ids.current(node.attrs.bid as string));
        return false;
      });
      const blocks = fromTiptap(editor.getJSON(), desk.ids, desk.newId).filter((b) => ids.has(b.id));
      return blocks.length ? { cell: cell.key, title: cell.title, blocks, selected: view.state.doc.textBetween(from, to, "\n") } : null;
    },
    replace: (changes) => {
      const now = new Map(fromTiptap(editor.getJSON(), desk.ids, desk.newId).map((b) => [b.id, b]));
      const at = new Map<string, { node: PMNode; pos: number }>();
      view.state.doc.forEach((node, pos) => {
        const id = node.attrs.bid ? desk.ids.current(node.attrs.bid as string) : "";
        if (id && node.type.name === "paragraph" && !at.has(id)) at.set(id, { node, pos });
      });
      const spots: { node: PMNode; pos: number; blocks: Replacement["blocks"] }[] = [];
      for (const { sent, blocks } of changes) {
        const id = desk.ids.current(sent.id);
        const [spot, block] = [at.get(id), now.get(id)];
        if (!spot || block?.kind !== "paragraph" || JSON.stringify(block.runs) !== JSON.stringify(sent.runs)) return GONE;
        spots.push({ ...spot, blocks });
      }
      if (now.size + spots.reduce((n, s) => n + s.blocks.length - 1, 0) > allow.max_blocks) return `이 칸에는 문단을 ${allow.max_blocks}개까지 둘 수 있어 적용하지 않았습니다.`;
      const { schema } = view.state;
      const tr = closeHistory(view.state.tr);
      // 뒤에서부터 — 앞의 자리가 밀리지 않게. 첫 문단은 원래 번호를, 나머지는 새 번호와 근거를 이어받을 자리(from)를 갖는다
      for (const { node, pos, blocks } of spots.sort((a, b) => b.pos - a.pos)) {
        const nodes = fitted(blocks, allow, line, desk.newId).map((b, i) => {
          const made = PMNode.fromJSON(schema, toNode(b as TextBlock));
          return made.type.create(i ? { ...made.attrs, bid: desk.newId() } : node.attrs, made.content);
        });
        tr.replaceWith(pos, pos + node.nodeSize, nodes);
        tr.setSelection(Selection.near(tr.doc.resolve(pos + nodes.reduce((n, x) => n + x.nodeSize, 0) - 1), -1));
      }
      view.dispatch(tr.scrollIntoView());
      view.dispatch(closeHistory(view.state.tr)); // 이어서 친 글과 한 묶음이 되지 않게
      return "";
    },
    remark: (next) => {
      if (desk.cited) view.dispatch(view.state.tr.setMeta(markKey, next).setMeta("addToHistory", false));
    },
    destroy: () => editor.destroy(),
  };
}

/** 지금 자리(고른 글)가 굵은가 — 이어 치면 굵게 들어가는가 */
function boldHere({ schema, selection: { from, to, empty, $from }, storedMarks, doc }: EditorState): boolean {
  const type = schema.marks.bold;
  return !!type && (empty ? !!type.isInSet(storedMarks ?? $from.marks()) : doc.rangeHasMark(from, to, type));
}

/** `text` 에서 지우면 `kept` 가 되는 자리들. 지우기만으로 되지 않으면 null. open = `kept` 는 앞부분뿐 — 그 뒤는 건드리지 않는다 */
function missing(text: string, kept: string, open: boolean): [number, number][] | null {
  const out: [number, number][] = [];
  let k = 0;
  for (let i = 0; i < text.length && !(open && k === kept.length); i++) {
    if (text[i] === kept[k]) {
      k++;
      continue;
    }
    const last = out[out.length - 1];
    if (last && last[1] === i) last[1] = i + 1;
    else out.push([i, i + 1]);
  }
  if (k !== kept.length) return null;
  // 서버는 끝과 겹친 빈칸도 다듬는다. 화면에서는 빈칸을 지우지 않는다 — 방금 친 띄어쓰기가 사라져 다음 말이 앞말에 붙는다
  const end = text.trimEnd().length;
  return out.map(([from, to]): [number, number] => (to === text.length ? [from, Math.min(to, end)] : [from, to])).filter(([from, to]) => text.slice(from, to).trim() !== "");
}

const isEmpty = (doc: PMNode): boolean => doc.childCount === 1 && doc.firstChild!.isTextblock && doc.firstChild!.content.size === 0;
