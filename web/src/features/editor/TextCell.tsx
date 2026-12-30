/** 글 칸 — 편집기를 붙일 자리만 만든다. 편집기는 이 칸이 사라질 때까지 한 번만 만들고, 다시 그려도 안쪽은 그대로다. */
import * as React from "react";
import type { Cell, Pictures } from "./api";
import type { Desk } from "./desk";
import { bulletAttrs, emptyNote } from "./model";
import { createTextCell } from "./textEditor";

export function TextCell({ cell, desk, pictures, labelledBy, describedBy }: { cell: Cell; desk: Desk; pictures: Pictures; labelledBy: string; describedBy: string }) {
  const host = React.useRef<HTMLDivElement>(null);
  const [empty, setEmpty] = React.useState(false);
  React.useEffect(() => {
    const handle = createTextCell(host.current!, cell, desk, pictures, { labelledBy, describedBy }, setEmpty);
    const remove = desk.add(handle);
    return () => {
      remove();
      handle.destroy();
    };
    // 문서를 새로 열면 desk 가 바뀌고 이 칸도 새로 만들어진다 (EditorDoc key)
  }, [cell, desk, pictures, labelledBy, describedBy]);
  return (
    <div className="ed-cell relative rounded-md px-2 py-1 ring-1 ring-transparent not-focus-within:hover:ring-border focus-within:ring-2 focus-within:ring-ring" {...bulletAttrs(cell.bullet)}>
      <div ref={host} />
      {empty && (
        <p aria-hidden="true" className={`pointer-events-none absolute top-1 leading-7 text-muted-foreground ${cell.bullet ? "left-7" : "left-2"}`}>
          {emptyNote(cell) || "여기에 쓰십시오"}
        </p>
      )}
    </div>
  );
}
