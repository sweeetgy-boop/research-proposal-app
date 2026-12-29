/** 내 글과 저장된 최신 글을 나란히 — 칸마다 어느 쪽을 쓸지 사람이 고른다. 서버는 아무것도 덮어쓰지 않았고 여기서도
 *  고르기 전에는 아무것도 바뀌지 않는다. */
import * as React from "react";
import { Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import type { CellPatch, EditDoc } from "./api";
import { asClipboard, differences } from "./model";

export function Compare({ latest, mine, held, onClose, onCopy, onApply }: { latest: EditDoc; mine: CellPatch[]; /** false = 남은 이전 글에서 가져온 것 */ held: boolean; onClose: () => void; onCopy: (text: string) => void; onApply: (keys: ReadonlySet<string>) => void }) {
  const rows = React.useMemo(() => differences(mine, latest), [mine, latest]);
  const open = React.useMemo(() => new Set(latest.cells.filter((c) => c.state === "editable" && latest.editable).map((c) => c.key)), [latest]);
  const [picked, setPicked] = React.useState<ReadonlySet<string>>(() => new Set(rows.filter((r) => open.has(r.key)).map((r) => r.key)));
  const toggle = (key: string, on: boolean) => {
    const next = new Set(picked);
    if (on) next.add(key);
    else next.delete(key);
    setPicked(next);
  };
  const whose = held ? "내 글" : "이전 글";
  return (
    <Dialog
      open
      onClose={onClose}
      title={`${whose}과 저장된 글 비교`}
      description={`${whose}을 쓸 칸을 고르면 저장된 최신 글 위에 그 칸만 ${whose}로 바꿉니다.`}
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
        {rows.map((r) => (
          <li key={r.key} className="space-y-2" data-testid="compare-row">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold">{r.title}</h3>
              <Button variant="ghost" size="sm" onClick={() => onCopy(asClipboard([{ title: r.title, text: r.mineText }]))} aria-label={`${r.title} ${whose} 복사`}>
                <Copy aria-hidden="true" />
                복사
              </Button>
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              <Side label={whose} text={r.mineText} />
              <Side label="저장된 글" text={r.theirs} />
            </div>
            {open.has(r.key) ? (
              <label className="flex items-center gap-2 text-sm">
                <Checkbox checked={picked.has(r.key)} onChange={(e) => toggle(r.key, e.target.checked)} />
                <span>
                  <span className="sr-only">{r.title} </span>{whose}로 쓰기
                </span>
              </label>
            ) : (
              <p className="text-sm text-muted-foreground">지금은 고칠 수 없는 칸이라 얹을 수 없습니다. 복사해 두십시오.</p>
            )}
          </li>
        ))}
      </ul>
    </Dialog>
  );
}

function Side({ label, text }: { label: string; text: string }) {
  return (
    <div className="min-w-0 rounded-md border p-3">
      <p className="mb-1 text-xs font-semibold text-muted-foreground">{label}</p>
      <p className="whitespace-pre-wrap break-words text-sm leading-6">{text || "(비어 있음)"}</p>
    </div>
  );
}
