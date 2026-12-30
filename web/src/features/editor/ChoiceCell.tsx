/** 선택 칸 — 하나만(라디오) 또는 여럿(체크). 라디오도 다시 눌러 비울 수 있다(서식의 빈칸). */
import * as React from "react";
import { Button } from "@/components/ui/button";
import type { Cell, ChoiceBlock } from "./api";
import { landIn, spotIn, type Desk } from "./desk";
import { ValueHistory } from "./undo";

export function ChoiceCell({ cell, block, desk, labelledBy, describedBy }: { cell: Cell; block: ChoiceBlock; desk: Desk; labelledBy: string; describedBy: string }) {
  const box = React.useRef<HTMLFieldSetElement>(null);
  const [picked, setPicked] = React.useState(block.selected);
  const [locked, setLocked] = React.useState(false);
  const now = React.useRef(picked);
  const past = React.useRef(new ValueHistory<string[]>(0));
  const name = React.useId();

  const put = React.useCallback(
    (next: string[]) => {
      now.current = next;
      setPicked(next);
      desk.changed(cell.key);
    },
    [cell.key, desk],
  );
  React.useEffect(
    () =>
      desk.add({
        key: cell.key,
        read: () => [{ ...block, selected: now.current }],
        undo: () => put(past.current.undo(now.current)),
        redo: () => put(past.current.redo(now.current)),
        focus: (where) => {
          if (where !== "keep" || !box.current?.contains(document.activeElement)) box.current?.querySelector("input")?.focus();
        },
        spot: () => spotIn(box.current, "input"),
        land: (at) => landIn(box.current, "input", at),
        lock: setLocked,
      }),
    [cell.key, block, desk, put],
  );
  const pick = (next: string[]) => {
    past.current.record(now.current, "pick");
    desk.recorded(cell.key);
    put(next);
  };
  return (
    <fieldset ref={box} disabled={locked} aria-labelledby={labelledBy} aria-describedby={describedBy} className="space-y-1" onFocus={() => desk.entered(cell.key)}>
      {block.options.map((o) => (
        <label key={o.key} className="flex min-h-9 items-center gap-2 text-sm">
          <input
            type={block.multiple ? "checkbox" : "radio"}
            name={name}
            className="size-4 accent-primary"
            checked={picked.includes(o.key)}
            onChange={(e) => {
              const rest = block.multiple ? picked.filter((k) => k !== o.key) : [];
              pick(e.target.checked ? [...rest, o.key] : rest);
            }}
          />
          {o.label}
        </label>
      ))}
      {!block.multiple && picked.length > 0 && (
        <Button variant="ghost" size="sm" onClick={() => pick([])} aria-label={`${cell.title} 선택 비우기`}>
          선택 비우기
        </Button>
      )}
    </fieldset>
  );
}
