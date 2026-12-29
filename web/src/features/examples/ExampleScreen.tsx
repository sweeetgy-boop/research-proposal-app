/** 예시 과제 화면 (ADR 0130) — 지어낸 과제의 문서들을 탭으로 읽는다. 고치기·저장·공유·내려받기 단추가 없다.
 *  "지어낸 예시" 표시는 화면 위에 붙어 다니고 문서 제목에도 있다. 항목 순서·이름·빈칸 문구는 모두 서버가 준다. */
import { Link, useParams, useSearchParams } from "react-router";
import { FileText, SquareCheckBig, Square } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Eyebrow } from "@/components/ui/eyebrow";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { TabPanel, Tabs } from "@/components/ui/tabs";
import { useExample, useExamples, type Example, type ExampleDoc, type ExampleSection, type ExampleTable } from "./api";

function DataTable({ table, label }: { table: ExampleTable; label: string }) {
  // 열이 많은 표(월별 일정 등)는 옆으로 밀어 본다 — 첫 열이 한 글자씩 꺾이지 않게 폭을 지킨다
  const first = table.columns.length > 6 ? " min-w-40" : "";
  return (
    <div role="region" aria-label={`${label} 표`} tabIndex={0} className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm" style={{ minWidth: `${Math.min(table.columns.length * 6, 62)}rem` }}>
        <thead className="bg-muted text-left">
          <tr>
            {table.columns.map((c, i) => (
              <th key={i} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, r) => (
            <tr key={r} className="border-t align-top">
              {row.map((cell, i) =>
                i === 0 && table.row_titles ? (
                  <th key={i} scope="row" className={`px-3 py-2 text-left font-medium${first}`}>
                    {cell}
                  </th>
                ) : (
                  <td key={i} className={`px-3 py-2 tabular-nums${i === 0 ? first : ""}`}>
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SectionBody({ section }: { section: ExampleSection }) {
  const note = section.note && <p className="text-sm italic text-muted-foreground">{section.note}</p>;
  if (note && !section.table) return note;
  if (section.kind === "choice") {
    return (
      <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm">
        {section.options.map((o) => (
          <li key={o.label} className={o.checked ? "flex items-center gap-1.5 font-semibold" : "flex items-center gap-1.5 text-muted-foreground"}>
            {o.checked ? <SquareCheckBig aria-hidden="true" className="size-4 shrink-0 text-primary" /> : <Square aria-hidden="true" className="size-4 shrink-0" />}
            {o.label}
            <span className="sr-only">{o.checked ? " — 고름" : " — 고르지 않음"}</span>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <div className="space-y-2">
      {section.text && <p className="break-words leading-relaxed">{section.text}</p>}
      {section.lines.length > 0 && (
        <ul className="space-y-1.5">
          {section.lines.map((line, i) => (
            <li key={i} className="flex gap-2 break-words leading-relaxed">
              <span aria-hidden="true" className="text-muted-foreground">
                ○
              </span>
              <span className="min-w-0">{line}</span>
            </li>
          ))}
        </ul>
      )}
      {section.table && <DataTable table={section.table} label={section.title} />}
      {note}
    </div>
  );
}

/** 잇달아 같은 묶음의 항목을 한 제목 아래로 */
function grouped(sections: ExampleSection[]): { group: string; items: ExampleSection[] }[] {
  const out: { group: string; items: ExampleSection[] }[] = [];
  for (const s of sections) {
    const last = out[out.length - 1];
    if (last && last.group === s.group) last.items.push(s);
    else out.push({ group: s.group, items: [s] });
  }
  return out;
}

function DocumentView({ doc }: { doc: ExampleDoc }) {
  return (
    <article aria-labelledby={`example-${doc.kind}`} className="rounded-xl border bg-card px-5 py-6 sm:px-8">
      <header className="border-b pb-4">
        <h2 id={`example-${doc.kind}`} className="text-xl font-bold">
          {doc.title}
        </h2>
        {doc.form && <p className="mt-1 text-sm text-muted-foreground">{doc.form}</p>}
      </header>
      {grouped(doc.sections).map((g, i) => (
        <section key={i} className="mt-6 space-y-5">
          {g.group && <h3 className="border-l-4 border-primary pl-3 text-base font-bold">{g.group}</h3>}
          {g.items.map((s, j) => {
            const Heading = g.group ? "h4" : "h3";
            return (
              <div key={j} className="space-y-2">
                <Heading className="text-sm font-semibold text-primary-soft-foreground">{s.title}</Heading>
                <SectionBody section={s} />
              </div>
            );
          })}
        </section>
      ))}
    </article>
  );
}

function ExampleView({ example }: { example: Example }) {
  const [params, setParams] = useSearchParams();
  useCrumbTitle(example.title);
  const docs = example.documents;
  const picked = docs.find((d) => d.kind === params.get("doc")) ?? docs[0];
  const open = (kind: string) => setParams({ doc: kind }, { replace: true });
  return (
    <div className="space-y-5">
      <header className="space-y-2">
        <Eyebrow>Example</Eyebrow>
        <h1 className="text-2xl font-bold leading-snug">{example.title}</h1>
        <p className="text-muted-foreground">{example.summary}</p>
      </header>
      <div
        role="note"
        data-testid="example-mark"
        className="sticky top-16 z-20 rounded-lg border border-warning/30 bg-apricot px-3 py-1.5 text-xs text-foreground sm:flex sm:items-center sm:gap-3 sm:px-4 sm:py-2.5 sm:text-sm"
      >
        <strong className="mr-1.5 whitespace-nowrap rounded-md bg-card px-1.5 text-apricot-foreground sm:mr-0 sm:px-2 sm:py-0.5">{example.mark}</strong>
        <span className="min-w-0 sm:flex-1">{example.notice}</span>
      </div>
      <Tabs label="예시 문서" items={docs.map((d) => ({ id: d.kind, label: d.label }))} value={picked?.kind ?? ""} onChange={open} />
      {docs.map((d) => (
        <TabPanel key={d.kind} id={d.kind} active={d === picked}>
          <DocumentView doc={d} />
        </TabPanel>
      ))}
      <p className="text-sm">
        <Link to="/new" className="font-semibold text-primary underline-offset-2 hover:underline">
          내 아이디어로 새 제안서 쓰기
        </Link>
      </p>
    </div>
  );
}

export default function ExampleScreen() {
  const { id } = useParams();
  const list = useExamples();
  const rows = list.data?.examples ?? [];
  const chosen = id ?? rows[0]?.id;
  const one = useExample(chosen);
  const others = rows.filter((r) => r.id !== chosen);
  return (
    <div className="mx-auto max-w-4xl space-y-6">
      {one.data ? (
        <ExampleView key={one.data.id} example={one.data} />
      ) : one.error || (id === undefined && list.error) ? (
        <ProblemBanner error={one.error ?? list.error} onRetry={() => void (one.error ? one.refetch() : list.refetch())} />
      ) : list.data && !chosen ? (
        <p className="text-muted-foreground">볼 수 있는 예시가 없습니다.</p>
      ) : (
        <SkeletonBlock />
      )}
      {others.length > 0 && (
        <nav aria-label="다른 예시" className="border-t pt-4">
          <h2 className="text-base font-semibold">다른 예시</h2>
          <ul className="mt-2 space-y-1">
            {others.map((r) => (
              <li key={r.id}>
                <Link to={`/examples/${r.id}`} className="inline-flex items-center gap-1.5 text-primary underline-offset-2 hover:underline">
                  <FileText aria-hidden="true" className="size-4" />
                  {r.title}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </div>
  );
}
