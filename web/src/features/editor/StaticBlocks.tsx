/** 보기만 하는 글 — 고칠 수 없는 칸·이전 버전. 비신뢰 글이라 글자로만 그린다. */
import type { Block, Cell, Pictures, Run, Span } from "./api";
import { pictureKey } from "./api";
import { bulletAttrs, mergedIn } from "./model";

const Runs = ({ runs }: { runs: readonly Run[] }) => <>{runs.map((r, i) => (r.bold ? <strong key={i}>{r.text}</strong> : <span key={i}>{r.text}</span>))}</>;

const cellBox = "border px-2 py-1.5 text-left align-top text-sm";

function StaticBlock({ block, pictures, label, spans }: { block: Block; pictures?: Pictures; label: string; spans?: readonly Span[] }) {
  if (block.kind === "paragraph") return <p className="break-words leading-7" data-mark={block.mark || undefined}><Runs runs={block.runs} /></p>;
  if (block.kind === "heading") return <p className="break-words font-bold leading-7"><Runs runs={block.runs} /></p>;
  if (block.kind === "list") {
    const Tag = block.ordered ? "ol" : "ul";
    return (
      <Tag className={block.ordered ? "list-decimal pl-6" : "list-disc pl-6"}>
        {block.items.map((runs, i) => (
          <li key={i}><Runs runs={runs} /></li>
        ))}
      </Tag>
    );
  }
  if (block.kind === "choice") {
    return (
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {block.options.map((o) => {
          const on = block.selected.includes(o.key);
          return (
            <li key={o.key} className={on ? "font-semibold" : "text-muted-foreground"}>
              {o.label} <span aria-hidden="true">{on ? "( ○ )" : "(   )"}</span>
              <span className="sr-only">{on ? "선택함" : "선택하지 않음"}</span>
            </li>
          );
        })}
      </ul>
    );
  }
  if (block.kind === "figure") {
    const known = pictures?.get(pictureKey(block));
    const caption = known?.caption || block.caption;
    return (
      <figure className="ed-picture">
        <div className="ed-picture-row">{known?.urls.map((url) => <img key={url} src={url} alt={caption || "그림"} />)}</div>
        <figcaption>{caption}</figcaption>
      </figure>
    );
  }
  const merged = mergedIn(spans);
  const named = block.rows.some((r) => r.title);
  if (!block.rows.length) return <p className="text-sm text-muted-foreground">(비어 있음)</p>;
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="group" aria-label={`${label} 표`}>
      <table className="w-full min-w-max border-collapse">
        <thead>
          <tr>
            {named && <th className={cellBox}><span className="sr-only">항목</span></th>}
            {block.columns.map((c) => <th key={c.key} scope="col" className={`${cellBox} bg-muted font-semibold`}>{c.title}</th>)}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((r, i) => (
            <tr key={r.key}>
              {named && <th scope="row" className={`${cellBox} bg-muted font-semibold`}>{r.title}</th>}
              {block.columns.map((c, j) => {
                const size = merged.get(`${i},${j}`);
                return size === null ? null : <td key={c.key} {...size} className={`${cellBox} max-w-80 whitespace-pre-wrap break-words`}>{r.cells[c.key] ?? ""}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function StaticBlocks({ cell, pictures }: { cell: Cell; pictures?: Pictures }) {
  if (!cell.blocks.length) return <p className="text-sm text-muted-foreground">(비어 있음)</p>;
  return (
    <div className="ed-static" {...bulletAttrs(cell.bullet)}>
      {cell.blocks.map((b) => <StaticBlock key={b.id} block={b} pictures={pictures} label={cell.title} spans={cell.spans} />)}
    </div>
  );
}
