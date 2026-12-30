/** 원문 조각 — 출처를 누르면 넓은 화면에서는 옆에, 좁은 화면에서는 아래에 뜬다. 문서 주인만 볼 수 있다(서버가 막는다). */
import * as React from "react";
import { X } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { imageUrl, type Ref, type SourcePiece, usePiece } from "./api";

type Table = NonNullable<SourcePiece["block"]["table"]>;

function PieceTable({ table }: { table: Table }) {
  const rows = Array.from({ length: table.rows }, (_, r) => table.cells.filter((c) => c.row === r));
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full border text-xs">
        <tbody>
          {rows.map((cells, r) => (
            <tr key={r}>
              {cells.map((c) => (
                <td key={c.col} rowSpan={c.row_span} colSpan={c.col_span} className="border px-2 py-1 align-top">
                  <UntrustedText text={c.text} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Piece({ docId, at }: { docId: string; at: Ref }) {
  const q = usePiece(docId, at);
  if (q.isPending) return <SkeletonBlock className="h-20" />;
  if (!q.data) return <ProblemBanner error={q.error} />;
  const { source, block } = q.data;
  const where = [...(block.page ? [`${block.page}쪽`] : []), ...block.path];
  return (
    <article className="space-y-1.5 rounded-lg border p-3">
      <UntrustedText as="p" className="break-words text-sm font-semibold" text={source.title || source.name} />
      <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={where.join(" · ")} />
      {block.table ? (
        <PieceTable table={block.table} />
      ) : block.figure ? (
        block.figure.image ? (
          <img src={imageUrl(docId, block.figure.image)} alt="원문의 그림" className="max-h-72 max-w-full" />
        ) : (
          <p className="text-sm">옮기지 못한 그림입니다. 원본 파일에서 보십시오.</p>
        )
      ) : (
        <UntrustedText as="p" className="break-words text-sm leading-relaxed" text={block.marker ? `${block.marker} ${block.text}` : block.text} />
      )}
    </article>
  );
}

export interface Opened {
  title: string;
  refs: Ref[];
}

/** sources — 지금 있는 자료의 번호. 뺀 자료의 원문은 서버에도 없다 */
export function SourcePane({ docId, sources, opened, onClose }: { docId: string; sources: ReadonlySet<string>; opened: Opened; onClose: () => void }) {
  const head = React.useRef<HTMLHeadingElement>(null);
  React.useEffect(() => head.current?.focus({ preventScroll: true }), [opened]);
  return (
    <aside
      aria-labelledby="source-pane-title"
      data-testid="source-pane"
      onKeyDown={(e) => e.key === "Escape" && onClose()}
      className="fixed inset-x-0 bottom-0 z-40 max-h-[60vh] space-y-2 overflow-y-auto rounded-t-xl border bg-card p-4 shadow-pop lg:sticky lg:inset-auto lg:top-20 lg:z-auto lg:max-h-[calc(100vh-6rem)] lg:self-start lg:rounded-xl lg:shadow-card"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 id="source-pane-title" ref={head} tabIndex={-1} className="text-base font-bold outline-none">
            원문
          </h3>
          <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={opened.title} />
        </div>
        <Button variant="ghost" size="icon" onClick={onClose} aria-label="원문 닫기">
          <X aria-hidden="true" />
        </Button>
      </div>
      {opened.refs.map((r) =>
        sources.has(r.source) ? (
          <Piece key={`${r.source}:${r.block}`} docId={docId} at={r} />
        ) : (
          <p key={`${r.source}:${r.block}`} className="rounded-lg border p-3 text-sm">
            뺀 자료라 원문을 볼 수 없습니다. 같은 파일을 다시 올리면 볼 수 있습니다.
          </p>
        ),
      )}
    </aside>
  );
}
