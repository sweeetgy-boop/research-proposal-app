/** 내 글과 저장된 최신 글을 나란히 — 칸마다 어느 쪽을 쓸지 사람이 고른다. 서버는 아무것도 덮어쓰지 않았고 여기서도
 *  고르기 전에는 아무것도 바뀌지 않는다. 고르지 않은 내 글은 보관함에 남는다(kept.ts). */
import * as React from "react";
import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import type { Block, Cell, EditDoc } from "./api";
import type { MineCell } from "./kept";
import { asClipboard, differences } from "./model";
import { StaticBlocks } from "./StaticBlocks";

export interface CompareProps {
  latest: EditDoc;
  mine: readonly MineCell[];
  /** 서버에 글만 남은 이전 글에서 가져온 것 — 굵기와 표는 남아 있지 않다 */
  old: boolean;
  onClose: () => void;
  onCopy: (text: string) => void;
  onApply: (keys: ReadonlySet<string>) => void;
}

export function Compare({ latest, mine, old, onClose, onCopy, onApply }: CompareProps) {
  const rows = React.useMemo(() => differences(mine, latest, old), [mine, latest, old]);
  const own = React.useMemo(() => new Set(mine.filter((m) => m.own).map((m) => m.key)), [mine]);
  const open = React.useMemo(() => new Set(latest.cells.filter((c) => c.state === "editable" && latest.editable).map((c) => c.key)), [latest]);
  const [picked, setPicked] = React.useState<ReadonlySet<string>>(() => new Set(rows.map((r) => r.cell.key).filter((key) => open.has(key) && own.has(key))));
  const toggle = (key: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(key);
    else next.delete(key);
    setPicked(next);
  };
  const whose = old ? "이전 글" : "내 글";
  return (
    <Dialog
      open
      onClose={onClose}
      title={`${whose}과 저장된 글 비교`}
      description={`${whose}을 쓸 칸을 고르면 저장된 최신 글 위에 그 칸만 ${whose}로 바꿉니다. 고르지 않은 칸의 ${whose}은 지우지 않고 남겨 둡니다.`}
      className="w-[min(96vw,64rem)]"
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            닫기
          </Button>
          <Button onClick={() => onApply(picked)} disabled={rows.length > 0 && picked.size === 0}>
            {rows.length ? `고른 ${picked.size}칸을 최신 글에 얹기` : "최신 글 열기"}
          </Button>
        </>
      }
    >
      {rows.length === 0 && <p className="text-sm">{whose}과 저장된 글이 같습니다.</p>}
      <ul className="space-y-5">
        {rows.map(({ cell, mine: blocks, mineText, sameText }) => {
          const { key, title } = cell;
          const label = old || own.has(key) ? whose : "이전에 자동 저장한 글";
          return (
            <li key={key} className="space-y-2" data-testid="compare-row">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">{title}</h3>
                <Button variant="ghost" size="sm" onClick={() => onCopy(asClipboard([{ title, text: mineText }]))} aria-label={`${title} ${label} 복사`}>
                  <Copy aria-hidden="true" />
                  복사
                </Button>
              </div>
              {!old && !own.has(key) && <p className="text-sm text-muted-foreground">이번에 고친 칸이 아닙니다. 전에 자동 저장만 해 둔 글이라 미리 고르지 않았습니다.</p>}
              {sameText && <p className="text-sm text-muted-foreground">글은 같고 굵은 글씨나 표의 자리가 다릅니다.</p>}
              <div className="grid gap-2 sm:grid-cols-2">
                <Side label={label} cell={cell} blocks={blocks} />
                <Side label="저장된 글" cell={cell} blocks={cell.blocks} />
              </div>
              {open.has(key) ? (
                <label className="flex items-center gap-2 text-sm">
                  <Checkbox checked={picked.has(key)} onChange={(e) => toggle(key, e.target.checked)} />
                  <span>
                    <span className="sr-only">{title} </span>{label}로 쓰기
                  </span>
                </label>
              ) : (
                <p className="text-sm text-muted-foreground">지금은 고칠 수 없는 칸이라 얹을 수 없습니다. 복사해 두십시오.</p>
              )}
            </li>
          );
        })}
      </ul>
    </Dialog>
  );
}

function Side({ label, cell, blocks }: { label: string; cell: Cell; blocks: Block[] }) {
  const own = blocks.filter((b) => b.kind !== "figure" && !(b.kind === "paragraph" && b.locked));
  return (
    <div className="min-w-0 rounded-md border p-3 text-sm">
      <p className="mb-1 text-xs font-semibold text-muted-foreground">{label}</p>
      <StaticBlocks cell={{ ...cell, title: `${cell.title} ${label}`, blocks: own }} />
    </div>
  );
}
