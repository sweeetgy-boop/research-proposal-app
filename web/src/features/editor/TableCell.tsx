/** 표 칸 — 셀마다 글자만 받는 칸(textarea). 표의 글에는 꾸밈이 없어 편집기가 필요 없고, 브라우저의 입력 칸이 한글 조합에 가장
 *  안전하다. 값은 화면 상태가 아니라 `rows` 에 두고 치는 동안 다시 그리지 않는다(글자가 겹치거나 사라지지 않게). */
import * as React from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { Cell, TableBlock, TableRow } from "./api";
import { landIn, spotIn, type Desk } from "./desk";
import { emptyNote, mergedIn } from "./model";
import { readPasted, removedMessage } from "./paste";
import { ValueHistory } from "./undo";

type Row = TableRow & { uid: string };

const canGrow = typeof CSS !== "undefined" && CSS.supports?.("field-sizing", "content");
function grow(el: HTMLTextAreaElement) {
  if (canGrow) return;
  el.style.height = "auto";
  el.style.height = `${el.scrollHeight + 2}px`;
}

export function TableCell({ cell, block, desk, describedBy }: { cell: Cell; block: TableBlock; desk: Desk; describedBy: string }) {
  const box = React.useRef<HTMLDivElement>(null);
  const made = React.useRef(0);
  const blank = React.useCallback((): Row => ({ uid: `new${++made.current}`, key: "", title: "", cells: {} }), []);
  const [first] = React.useState<Row[]>(() => block.rows.map((r, i) => ({ ...r, cells: { ...r.cells }, uid: `r${i}` })));
  const rows = React.useRef<Row[]>(first);
  const past = React.useRef(new ValueHistory<Row[]>());
  const [shape, setShape] = React.useState<Row[]>(first); // 줄의 모양(더하기·지우기)이 바뀔 때만 다시 그린다
  const [locked, setLocked] = React.useState(false);

  const put = React.useCallback((next: Row[]) => {
    rows.current = next;
    setShape(next);
  }, []);
  /** 값 → 입력 칸 (실행 취소 뒤에만) */
  const pour = React.useCallback(() => {
    for (const el of box.current?.querySelectorAll("textarea") ?? []) {
      const value = rows.current.find((r) => r.uid === el.dataset.row)?.cells[el.dataset.col ?? ""] ?? "";
      if (el.value !== value) el.value = value;
      grow(el);
    }
  }, []);
  React.useLayoutEffect(pour, [shape, pour]);

  const change = (spot: string, next: Row[]) => {
    if (past.current.record(rows.current, spot)) desk.recorded(cell.key);
    rows.current = next;
    desk.changed(cell.key);
  };

  React.useEffect(
    () =>
      desk.add({
        key: cell.key,
        read: () => [
          {
            kind: "table",
            id: block.id,
            columns: block.columns,
            fixed_rows: block.fixed_rows,
            max_rows: block.max_rows,
            rows: rows.current.map(({ key, title, cells }, i) => ({ key: key || `r${i}`, title, cells })),
          },
        ],
        undo: () => {
          put(past.current.undo(rows.current));
          pour();
          desk.changed(cell.key);
        },
        redo: () => {
          put(past.current.redo(rows.current));
          pour();
          desk.changed(cell.key);
        },
        focus: (where) => {
          const all = box.current?.querySelectorAll<HTMLElement>("textarea, button") ?? [];
          if (where !== "keep" || !box.current?.contains(document.activeElement)) all[where === "end" ? all.length - 1 : 0]?.focus();
        },
        spot: () => spotIn(box.current, "textarea"),
        land: (at) => landIn(box.current, "textarea", at),
        lock: setLocked,
      }),
    [cell.key, block, desk, put, pour],
  );

  const full = !block.fixed_rows && shape.length >= Math.min(block.max_rows, cell.allow.max_blocks);
  const named = shape.some((r) => r.title);
  const merged = mergedIn(cell.spans);
  const headCell = "border bg-muted px-2 py-1.5 text-left text-sm font-semibold";
  const name = (r: Row, i: number, column: string) => `${cell.title} ${r.title || `${i + 1}번째 줄`} ${column}`;
  return (
    <div ref={box} className="ed-grid space-y-2" onFocus={() => desk.entered(cell.key)}>
      <div className="relative overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              {named && <th className={headCell}><span className="sr-only">항목</span></th>}
              {block.columns.map((c) => <th key={c.key} scope="col" className={headCell}>{c.title}</th>)}
              {!block.fixed_rows && <th className={headCell}><span className="sr-only">줄 지우기</span></th>}
            </tr>
          </thead>
          <tbody>
            {shape.map((r, i) => (
              <tr key={r.uid}>
                {named && <th scope="row" className={headCell}>{r.title}</th>}
                {block.columns.map((c, j) => merged.get(`${i},${j}`) !== null && (
                  <td key={c.key} {...merged.get(`${i},${j}`)} className="min-w-24 border p-0 align-top">
                    <textarea
                      rows={1}
                      lang="ko"
                      spellCheck={false}
                      data-row={r.uid}
                      data-col={c.key}
                      defaultValue={r.cells[c.key] ?? ""}
                      aria-label={name(r, i, c.title)}
                      aria-describedby={describedBy}
                      readOnly={locked}
                      className="block bg-transparent px-2 py-1.5 text-base outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring sm:text-sm"
                      onChange={(e) => {
                        const { value } = e.currentTarget;
                        change(`${r.uid}/${c.key}`, rows.current.map((x) => (x.uid === r.uid ? { ...x, cells: { ...x.cells, [c.key]: value } } : x)));
                        grow(e.currentTarget);
                      }}
                      onPaste={(e) => {
                        const { removed } = readPasted(e.clipboardData.getData("text/html"), "", { blocks: ["paragraph"], bold: false }, true, desk.newId);
                        if (removed.length) desk.say(removedMessage(removed));
                      }}
                    />
                  </td>
                ))}
                {!block.fixed_rows && (
                  <td className="w-10 border p-0 text-center align-top">
                    <Button
                      variant="ghost"
                      size="icon"
                      disabled={locked}
                      aria-label={`${cell.title} ${i + 1}번째 줄 지우기`}
                      onClick={() => {
                        const next = rows.current.filter((x) => x.uid !== r.uid);
                        change("rows", next);
                        put(next);
                        const nearby = next[Math.min(i, next.length - 1)];
                        requestAnimationFrame(() => (nearby ? box.current?.querySelector<HTMLElement>(`textarea[data-row="${nearby.uid}"]`) : box.current?.querySelector("button"))?.focus());
                      }}
                    >
                      <X aria-hidden="true" />
                    </Button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!block.fixed_rows && (
        <Button
          variant="outline"
          size="sm"
          disabled={locked || full}
          aria-label={`${cell.title} 줄 더하기`}
          onClick={() => {
            const row = blank();
            const next = [...rows.current, row];
            change("rows", next);
            put(next);
            requestAnimationFrame(() => box.current?.querySelector<HTMLElement>(`textarea[data-row="${row.uid}"]`)?.focus());
          }}
        >
          <Plus aria-hidden="true" />
          줄 더하기
        </Button>
      )}
      {emptyNote(cell) && <p className="text-xs text-muted-foreground">줄을 {emptyNote(cell)}</p>}
      {full && <p className="text-xs text-muted-foreground">더 넣을 수 없습니다 — {shape.length}줄까지입니다.</p>}
    </div>
  );
}
