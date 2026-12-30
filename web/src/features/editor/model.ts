/** 편집 화면의 순수 함수 — 칸의 글 읽기·견주기·상태 문구. 칸을 고칠 수 있는지·굵게가 나가는지는 서버가 정한다. */
import type { Block, Cell, CellPatch, Conflict, EditDoc, Leftover, Run, Span, TableRow } from "./api";
import type { Status } from "./session";
import type * as React from "react";

export const plain = (runs: readonly Run[]): string => runs.map((r) => r.text).join("");

const rowLine = (row: TableRow, columns: readonly { key: string }[]) =>
  [row.title, ...columns.map((c) => (row.cells[c.key] ?? "").trim())].filter(Boolean).join(" · ");

/** 합쳐진 표 — 자리("줄,열") → 크기. 가려진 자리는 null 이라 그리지 않는다 */
export function mergedIn(spans: readonly Span[] | undefined): ReadonlyMap<string, { rowSpan: number; colSpan: number } | null> {
  const out = new Map<string, { rowSpan: number; colSpan: number } | null>();
  for (const s of spans ?? []) {
    for (let r = 0; r < s.rows; r++) for (let c = 0; c < s.cols; c++) out.set(`${s.row + r},${s.col + c}`, null);
    out.set(`${s.row},${s.col}`, { rowSpan: s.rows, colSpan: s.cols });
  }
  return out;
}

/** 칸의 글만 — 문단·목록 항목·표 줄마다 한 줄. 견주기와 [내 글 복사]에 쓴다 */
export function textOf(blocks: readonly Block[]): string {
  const lines: string[] = [];
  for (const b of blocks) {
    if (b.kind === "figure" || (b.kind === "paragraph" && b.locked)) continue;
    if (b.kind === "table") {
      for (const row of b.rows) if (b.columns.some((c) => (row.cells[c.key] ?? "").trim())) lines.push(rowLine(row, b.columns));
    } else if (b.kind === "choice") {
      for (const o of b.options) if (b.selected.includes(o.key)) lines.push(o.label);
    } else if (b.kind === "list") lines.push(...b.items.map(plain));
    else lines.push(plain(b.runs));
  }
  return lines.map((l) => l.trim()).filter(Boolean).join("\n");
}

/** 이웃한 같은 굵기를 합치고 앞뒤 빈칸을 뗀 것 */
function bare(runs: readonly Run[]): [string, boolean][] {
  const out: [string, boolean][] = [];
  for (const r of runs) {
    const last = out[out.length - 1];
    if (last && last[1] === r.bold) last[0] += r.text;
    else if (r.text) out.push([r.text, r.bold]);
  }
  if (out.length) {
    out[0]![0] = out[0]![0].trimStart();
    out[out.length - 1]![0] = out[out.length - 1]![0].trimEnd();
  }
  return out.filter(([text]) => text);
}

/** 사람이 쓴 것이 같은가 — 글뿐 아니라 굵은 자리, 표의 열과 줄, 고른 항목까지. 문단 번호·그림·앱이 붙인 글은 보지 않는다 */
export function sameContent(a: readonly Block[], b: readonly Block[]): boolean {
  return shape(a) === shape(b);
}
function shape(blocks: readonly Block[]): string {
  const out: unknown[] = [];
  for (const b of blocks) {
    if (b.kind === "figure" || (b.kind === "paragraph" && b.locked)) continue;
    if (b.kind === "table") {
      const rows = b.rows.map((r) => [r.title, ...b.columns.map((c) => (r.cells[c.key] ?? "").trim())]);
      out.push(...(b.fixed_rows ? rows : rows.filter((r) => r.some(Boolean))));
    } else if (b.kind === "choice") out.push([...b.selected].sort());
    else if (b.kind === "list") out.push(["list", b.ordered, b.items.map(bare)]);
    else if (bare(b.runs).length) out.push([b.kind, b.kind === "heading" ? b.level : 0, bare(b.runs)]);
  }
  return JSON.stringify(out);
}

/** 내 글과 저장된 글이 다른 칸 — 문서의 칸 순서. sameText = 글은 같고 굵기나 표의 자리만 다르다 */
export interface Difference { cell: Cell; mine: Block[]; mineText: string; sameText: boolean }

/** textOnly = 글만 남은 이전 글 — 굵기가 없으니 글로만 견준다 */
export function differences(mine: readonly CellPatch[], latest: EditDoc, textOnly = false): Difference[] {
  const byKey = new Map(mine.map((m) => [m.key, m.blocks]));
  return latest.cells.flatMap((cell) => {
    const blocks = byKey.get(cell.key);
    if (!blocks) return [];
    const mineText = textOf(blocks);
    const sameText = mineText === textOf(cell.blocks);
    return (textOnly ? sameText : sameContent(blocks, cell.blocks)) ? [] : [{ cell, mine: blocks, mineText, sameText }];
  });
}

/** 고른 칸만 내 글로 바꾼 최신 문서. 최신에서 고칠 수 없게 된 칸에는 얹지 않는다. 그림·앱이 붙인 글은 최신 것을 둔다 */
export function overlay(latest: EditDoc, mine: readonly CellPatch[], keys: ReadonlySet<string>): { doc: EditDoc; changed: string[] } {
  const byKey = new Map(mine.filter((m) => keys.has(m.key)).map((m) => [m.key, m.blocks]));
  const changed: string[] = [];
  const cells = latest.cells.map((cell): Cell => {
    const blocks = byKey.get(cell.key);
    if (!blocks || cell.state !== "editable") return cell;
    changed.push(cell.key);
    const kept = cell.blocks.filter((b) => b.kind === "figure" || (b.kind === "paragraph" && b.locked));
    return { ...cell, blocks: [...blocks, ...kept] };
  });
  return { doc: { ...latest, cells }, changed };
}

/** 여러 칸의 글을 붙여 넣기 좋은 글로 — 칸 이름 다음 줄부터 글 */
export function asClipboard(parts: readonly { title: string; text: string }[]): string {
  return parts.map((p) => `[${p.title}]\n${p.text}`).join("\n\n");
}

const WHO: Record<Conflict["by"], string> = {
  person: "다른 화면에서 고쳤습니다",
  ai: "그 사이 AI가 이 문서를 바꿨습니다",
  unknown: "그 사이 이 문서가 바뀌었습니다",
};
export const conflictTitle = (c: Conflict | null): string => WHO[c?.by ?? "unknown"] ?? WHO.unknown;

/** 저장하면 앱이 다시 만드는 것이 있는 문서인가 — 보기만 하는 칸이나 문단 뒤의 출처 번호 */
export const madeByApp = (doc: EditDoc): boolean =>
  doc.cells.some((c) => c.state === "fixed" || c.state === "computed" || c.blocks.some((b) => b.kind === "paragraph" && !!b.mark));

/** 머리표 — 모양은 editor.css. `{n}` 이 들어 있으면 문단 순서를 센다 */
export function bulletAttrs(bullet: string | undefined): { "data-bullet"?: string; style?: React.CSSProperties } {
  if (!bullet) return {};
  const [before = "", after] = bullet.split("{n}");
  const css = (text: string) => JSON.stringify(text);
  if (after === undefined) return { "data-bullet": "on", style: { "--ed-bullet": css(before) } as React.CSSProperties };
  return { "data-bullet": "number", style: { "--ed-bullet": css(before), "--ed-bullet-after": css(after) } as React.CSSProperties };
}

/** 비워 두면 파일에 대신 나가는 글이 있는 칸의 안내 */
export const emptyNote = (cell: Cell): string => (cell.empty ? `비워 두면 파일에는 이렇게 나갑니다: ${cell.empty}` : "");

/** 문서의 칸을 묶음(`group`)이 이어지는 동안 한 덩어리로 */
export function grouped(cells: readonly Cell[]): { group: string; cells: Cell[] }[] {
  const out: { group: string; cells: Cell[] }[] = [];
  for (const cell of cells) {
    const last = out[out.length - 1];
    if (last && last.group === cell.group) last.cells.push(cell);
    else out.push({ group: cell.group, cells: [cell] });
  }
  return out;
}

export const clock = (iso: string): string => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" });
};

/** 도구 막대의 저장 상태 한 줄 */
export function statusText(status: Status, working: boolean): string {
  switch (status.kind) {
    case "dirty":
    case "saving":
      return "자동 저장하는 중";
    case "auto":
      return `${clock(status.at)} 자동 저장됨 — [저장]하면 새 버전이 됩니다`;
    case "offline":
      return "연결이 끊겨 저장하지 못했습니다 — 다시 시도하는 중";
    case "login":
      return "로그인이 풀려 저장하지 못했습니다";
    case "conflict":
      return "다른 곳에서 바뀌어 저장을 멈췄습니다";
    case "locked":
      return "지금은 고칠 수 없습니다";
    case "rejected":
      return "저장하지 못한 칸이 있습니다";
    case "gone":
      return "문서를 찾을 수 없습니다";
    default:
      return working ? "자동 저장한 글이 있습니다 — [저장]하면 새 버전이 됩니다" : "모두 저장됨";
  }
}

/** 남은 이전 글을 가져올 수 있는 칸 — 글 칸만(줄마다 문단 하나). 표·선택 칸은 글만 남아 있어 복사만 된다 */
export function leftoverCells(left: Leftover, doc: EditDoc, newId: () => string): CellPatch[] {
  const shape = new Map(doc.cells.map((c) => [c.key, c.shape]));
  return left.cells
    .filter((c) => ["line", "lines"].includes(shape.get(c.key) ?? ""))
    .map((c) => ({
      key: c.key,
      blocks: (shape.get(c.key) === "line" ? [c.text.replace(/\s*\n\s*/g, " ")] : c.text.split("\n"))
        .filter((t) => t.trim())
        .map((text) => ({ kind: "paragraph" as const, id: newId(), runs: [{ text, bold: false }] })),
    }));
}
