/** 본문 읽기 — 한 번에 한 부분(장)만 그린다(본문이 수백 쪽일 수 있다). 번호와 출처 글은 서버의 값이다.
 *  고치기는 여기서 하지 않는다. 공유받은 사람에게는 출처가 글로만 보인다(원문 단추가 없다). */
import * as React from "react";
import { TriangleAlert } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { type Block, type Check, type FigureBlock, imageUrl, type Paragraph, type ReportView, type TableBlock, useSaveContent } from "./api";
import { EditHere } from "./EditHere";
import { type Names, needsOf, objectName, type Part, partPlace, piecesOf, referencesOf, titleName, titleNote, titlePlace, withNumbers, withoutCheck } from "./model";
import type { Opened } from "./SourcePane";

interface Shared {
  view: ReportView;
  names: Names;
  /** 없으면(공유받은 사람) 원문을 열 수 없다 */
  onSource?: (opened: Opened) => void;
  onNumber?: (id: string) => void;
  /** 쓰는 동안 — 저장할 수 없다 */
  locked?: boolean;
}
const NoteContext = React.createContext<ReadonlyMap<string, string>>(new Map());
const ALIGN = { left: "text-left", center: "text-center", right: "text-right", justify: "text-justify" } as const;

function Note({ block, onSource }: { block: Block; onSource: Shared["onSource"] }) {
  const text = React.useContext(NoteContext).get(block.id) ?? "";
  if (!text && !(onSource && block.refs.length)) return null;
  if (!onSource) return <UntrustedText className="text-xs text-muted-foreground" text={text} />;
  return (
    <button
      type="button"
      className="inline-block min-h-8 break-words rounded py-1 text-left text-xs text-primary-soft-foreground underline underline-offset-2 hover:bg-accent"
      onClick={() => onSource({ title: text, refs: block.refs })}
      aria-label={`원문 보기 ${text}`}
    >
      {text || "출처"}
    </button>
  );
}

const Mine = () => <span className="mr-1 rounded border px-1.5 py-0.5 text-xs text-muted-foreground">직접 고침</span>;

/** 원문과 견주어 볼 문장 — 까닭은 서버의 글. 버리지도 고치지도 않고 사람이 보고 정한다 */
function CheckNote({ p, check, view, onSource, locked }: { p: Paragraph; check: Check } & Omit<Shared, "names">) {
  const save = useSaveContent(view.doc_id);
  const note = React.useContext(NoteContext).get(p.id) ?? "";
  const confirm = () =>
    save.mutate({ base_version: view.version, content: withoutCheck(view.report, p.id, check) }, { onSuccess: () => document.getElementById(`b-${p.id}`)?.focus({ preventScroll: true }) });
  return (
    <li className="space-y-1.5">
      <UntrustedText as="p" className="break-words" text={check.reason} />
      <div className="flex flex-wrap gap-2">
        {onSource && p.refs.length > 0 && (
          <Button variant="outline" size="sm" onClick={() => onSource({ title: note, refs: p.refs })} aria-label={`견주어 볼 원문 보기 ${note}`}>
            원문 보기
          </Button>
        )}
        <Button variant="outline" size="sm" disabled={locked || save.isPending} onClick={confirm} aria-label={`확인했습니다 — ${check.text.slice(0, 40)}`}>
          확인했습니다
        </Button>
        <EditHere view={view} at={p.id} name={check.text.slice(0, 40)} locked={locked} />
      </div>
      <ProblemBanner error={save.error} />
    </li>
  );
}

/** 비워 둔 자리와 사람이 볼 것 — 까닭마다 다른 말을 한다 */
function NeedsNote({ p, view, onNumber, locked }: { p: Paragraph } & Pick<Shared, "view" | "onNumber" | "locked">) {
  const { numbers, number, hand, other } = needsOf(p);
  const empty = !p.text.trim();
  const item = (id: string) => (view.editable ? view.number_conflicts.find((c) => c.id === id)?.item : undefined) ?? "";
  // 직접 고칠 자리에는 숫자를 고르라고 하지 않는다 — 이미 고른 숫자로 채우지 못한 곳이다
  const why = hand
    ? `고른 숫자로 다시 쓰지 못${empty ? "해 비워 둔 자리입니다" : "했습니다"}. 직접 고쳐 주십시오.`
    : number
      ? empty
        ? "자료마다 숫자가 달라 비워 둔 자리입니다."
        : "자료마다 다른 숫자가 들어 있습니다."
      : other
        ? "확인이 필요합니다."
        : "";
  if (!why) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed border-warning/60 bg-apricot/30 px-3 py-2 text-sm" data-testid={`needs-${p.id}`}>
      <span>확인 필요 — {why}</span>
      {onNumber &&
        !hand &&
        numbers.map((id) => (
          <button key={id} type="button" className="min-h-8 underline underline-offset-2" onClick={() => onNumber(id)} aria-label={`숫자 고르기${item(id) && ` — ${item(id)}`}`}>
            숫자 고르기
          </button>
        ))}
      {(hand || other) && <EditHere view={view} at={p.id} name={p.text.slice(0, 40) || "비어 있는 자리"} locked={locked} />}
    </div>
  );
}

function ParagraphView({ p, ...shared }: { p: Paragraph } & Shared) {
  const { view, names, onSource } = shared;
  if (!p.text.trim() && p.needs.length > 0)
    return (
      <div id={`b-${p.id}`} tabIndex={-1}>
        <NeedsNote p={p} {...shared} />
      </div>
    );
  const text = (
    <p id={`b-${p.id}`} tabIndex={-1} className="break-words text-sm leading-7">
      {piecesOf(p).map((x, i) =>
        x.check ? (
          <mark key={i} className="bg-apricot/60 text-foreground underline decoration-warning decoration-wavy underline-offset-4">
            <TriangleAlert className="mr-0.5 inline size-3.5" aria-hidden="true" />
            <span className="sr-only">견주어 볼 문장: </span>
            <UntrustedText text={withNumbers(x.text, names)} bold={x.bold} />
          </mark>
        ) : (
          <UntrustedText key={i} text={withNumbers(x.text, names)} bold={x.bold} />
        ),
      )}{" "}
      {onSource && p.origin === "user" && <Mine />}
      {p.quote && <span className="mr-1 rounded bg-mint px-1.5 py-0.5 text-xs text-mint-foreground">인용</span>}
      <Note block={p} onSource={onSource} />
    </p>
  );
  if (!view.editable || p.checks.length === 0)
    return p.needs.length === 0 ? (
      text
    ) : (
      <div className="space-y-1.5">
        {text}
        <NeedsNote p={p} {...shared} />
      </div>
    );
  return (
    <div className="space-y-1.5" data-testid={`checked-${p.id}`}>
      {text}
      <NeedsNote p={p} {...shared} />
      <ul aria-label="견주어 볼 까닭" className="space-y-2 rounded-md border border-warning/60 px-3 py-2 text-sm">
        {p.checks.map((c, i) => (
          <CheckNote key={i} p={p} check={c} {...shared} />
        ))}
      </ul>
    </div>
  );
}

function Notes({ block, names }: { block: TableBlock | FigureBlock; names: Names }) {
  return block.notes.map((n, i) => <UntrustedText key={i} as="p" className="break-words text-xs text-muted-foreground" text={`주: ${withNumbers(n, names)}`} />);
}

/** 고르지 않은 숫자가 든 표·그림의 안내 — 주인에게만 온다. 표의 주석(`notes`)이 아니라 저장하지 않는 글이다 */
function ObjectNotices({ id, at, name, view, locked }: { id: string; at: string; name: string } & Pick<Shared, "view" | "locked">) {
  const mine = view.editable ? (view.object_notices ?? []).filter((n) => n.id === id) : [];
  return (
    mine.length > 0 && (
      <div className="space-y-1">
        {mine.map((n, i) => <Warning key={i} text={n.text} />)}
        <EditHere view={view} at={at} name={name} locked={locked} />
      </div>
    )
  );
}
/** 고르지 않은 숫자가 든 제목의 안내 */
function TitleNotices({ id, view, names, locked }: { id: string } & Pick<Shared, "view" | "names" | "locked">) {
  const mine = view.editable ? (view.title_notices ?? []).filter((n) => n.id === id) : [];
  return (
    mine.length > 0 && (
      <div className="space-y-1">
        {mine.map((n, i) => <Warning key={i} text={`${id === "front" ? "표지 제목" : "제목"}에 고르지 않은 숫자가 있습니다. 직접 고쳐 주십시오. ${titleNote(n)}`} />)}
        <EditHere view={view} at={titlePlace(id)} name={titleName(id, view, names)} locked={locked} />
      </div>
    )
  );
}
const Warning = ({ text }: { text: string }) => (
  <p className="break-words text-left text-xs font-normal" data-testid="number-left">
    <TriangleAlert className="mr-1 inline size-3.5 text-warning" aria-hidden="true" />
    <UntrustedText text={text} />
  </p>
);

function TableView({ t, view, names, onSource, locked }: { t: TableBlock } & Shared) {
  return (
    <figure id={`b-${t.id}`} tabIndex={-1} className="space-y-1">
      <figcaption className="text-center text-sm font-medium">
        <UntrustedText text={names.get(t.id)?.caption || t.title} />
      </figcaption>
      <div className="max-w-full overflow-x-auto">
        <table className="mx-auto border text-xs">
          <tbody>
            {t.rows.map((row, i) => (
              <tr key={i}>
                {row.map((c, j) => {
                  const Tag = c.header ? "th" : "td";
                  return (
                    <Tag key={j} rowSpan={c.rowspan} colSpan={c.colspan} className={`border px-2 py-1 ${ALIGN[c.align]} ${c.header ? "bg-muted font-semibold" : ""}`}>
                      <UntrustedText text={c.text} />
                    </Tag>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Notes block={t} names={names} />
      <ObjectNotices id={t.id} at={t.id} name={objectName(t.id, names)} view={view} locked={locked} />
      <div className="text-center">
        {onSource && t.origin === "user" && <Mine />}
        <Note block={t} onSource={onSource} />
      </div>
    </figure>
  );
}

function FigureView({ f, view, names, onSource, locked }: { f: FigureBlock } & Shared) {
  const caption = names.get(f.id)?.caption || f.title;
  return (
    <figure id={`b-${f.id}`} tabIndex={-1} className="space-y-1 text-center">
      {f.image ? (
        <img src={imageUrl(view.doc_id, f.image)} alt={f.title || "제목 없는 그림"} loading="lazy" className="mx-auto max-h-[28rem] max-w-full" />
      ) : (
        <p className="rounded-md border border-dashed p-3 text-sm text-muted-foreground">그림을 옮기지 못했습니다.</p>
      )}
      <figcaption className="text-sm font-medium">
        <UntrustedText text={caption} />
      </figcaption>
      <Notes block={f} names={names} />
      <ObjectNotices id={f.id} at={`${f.id}.title`} name={objectName(f.id, names)} view={view} locked={locked} />
      {onSource && f.origin === "user" && <Mine />}
      <Note block={f} onSource={onSource} />
    </figure>
  );
}

function Blocks({ blocks, ...shared }: { blocks: Block[] } & Shared) {
  return blocks.map((b) =>
    b.kind === "paragraph" ? <ParagraphView key={b.id} p={b} {...shared} /> : b.kind === "table" ? <TableView key={b.id} t={b} {...shared} /> : <FigureView key={b.id} f={b} {...shared} />,
  );
}

function Front({ view }: { view: ReportView }) {
  const { front } = view.report;
  const people: Record<string, string[]> = {
    researchers: front.researchers.map((r) => [r.role, r.rank, r.name, r.affiliation && `(${r.affiliation})`].filter(Boolean).join(" ")),
    advisors: front.advisors.map((a) => [a.organization, a.name].filter(Boolean).join(" ")),
    participation: front.participation.map((p) => [p.name, p.part, p.note].filter(Boolean).join(" · ")),
  };
  const texts = front as unknown as Record<string, unknown>;
  const rows: [string, string[]][] = [
    ...Object.entries(view.labels.front).map(([k, label]): [string, string[]] => [label, people[k] ?? (typeof texts[k] === "string" && texts[k] ? [texts[k]] : [])]),
    ...Object.entries(view.labels.bibliographic).map(([k, label]): [string, string[]] => [label, front.bibliographic[k] ? [front.bibliographic[k]] : []]),
  ];
  return (
    <dl className="divide-y text-sm">
      {rows.map(([label, values], i) => (
        <div key={i} className="grid gap-x-3 py-1.5 sm:grid-cols-[10rem_minmax(0,1fr)]">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="min-w-0 break-words">
            {values.length === 0 ? <span className="text-muted-foreground">(빈칸)</span> : values.map((v, n) => <UntrustedText key={n} as="p" text={v} />)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

const DEPTH = ["", "", "pl-2", "pl-4", "pl-6"];

function PartView({ part, ...shared }: { part: Part } & Shared) {
  const { view, names } = shared;
  const r = view.report;
  const chapter = r.chapters.find((c) => c.id === part.id);
  if (chapter)
    return chapter.sections.map((s) => (
      <section key={s.id} className={`space-y-3 ${DEPTH[s.level - 1] ?? ""}`} aria-labelledby={`b-${s.id}`}>
        <h4 id={`b-${s.id}`} tabIndex={-1} className="break-words pt-2 text-base font-semibold">
          {names.get(s.id)?.heading || s.title}
        </h4>
        <TitleNotices id={s.id} view={view} names={names} locked={shared.locked} />
        {s.blocks.length === 0 ? <p className="text-sm text-muted-foreground">아직 쓴 글이 없습니다.</p> : <Blocks blocks={s.blocks} {...shared} />}
      </section>
    ));
  const appendix = r.appendices.find((a) => a.id === part.id);
  if (appendix) return <Blocks blocks={appendix.blocks} {...shared} />;
  if (part.id === "practical") return <Blocks blocks={r.practical} {...shared} />;
  if (part.id === "references") {
    // 번호와 차례는 서버가 준 목록(numbers)의 것 — 출처의 "[2, 4쪽]" 과 같은 번호다
    return (
      <ul className="space-y-1.5 text-sm">
        {referencesOf(view).map((n) => (
          <li key={n.id} className="break-words">
            {n.number} <UntrustedText text={n.text} />
          </li>
        ))}
      </ul>
    );
  }
  if (part.id === "summary")
    return Object.entries(view.labels.summary).map(([key, label]) => {
      const list = (r.summary as Record<string, Paragraph[]>)[key] ?? [];
      return (
        <section key={key} className="space-y-2">
          <h4 className="pt-2 text-base font-semibold">{label}</h4>
          {list.length === 0 ? <p className="text-sm text-muted-foreground">(빈칸)</p> : <Blocks blocks={list} {...shared} />}
        </section>
      );
    });
  return <Front view={view} />;
}

export function ReportBody({ parts, part, onPart, onCheck, ...shared }: { parts: Part[]; part: string; onPart: (id: string) => void; onCheck?: () => void } & Shared) {
  const id = React.useId();
  const notes = React.useMemo(() => new Map(shared.view.notes.map((n) => [n.id, n.text])), [shared.view.notes]);
  const now = parts.find((p) => p.id === part) ?? parts[0]!;
  return (
    <NoteContext.Provider value={notes}>
      <div className="space-y-3">
        {shared.view.editable && shared.view.checks_pending > 0 && (
          <div data-testid="checks-pending" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/60 px-3 py-2 text-sm">
            <TriangleAlert className="size-4 shrink-0" aria-hidden="true" />
            <span className="min-w-0">확인할 문장이 든 문단이 {shared.view.checks_pending}곳 남았습니다.</span>
            <Button variant="outline" size="sm" onClick={onCheck}>
              그 문장으로 가기
            </Button>
          </div>
        )}
        <div className="space-y-1">
          <Label htmlFor={id}>볼 곳</Label>
          <Select id={id} value={now.id} onChange={(e) => onPart(e.target.value)}>
            {parts.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </Select>
        </div>
        <EditHere view={shared.view} at={partPlace(now.id, shared.view)} name={now.title} locked={shared.locked}>
          이 부분을 편집 화면에서 고치기
        </EditHere>
        <article className="space-y-3" data-testid="report-part" aria-labelledby={`b-${now.id}`}>
          <h3 id={`b-${now.id}`} tabIndex={-1} className="break-words text-lg font-bold">
            {now.title}
          </h3>
          <TitleNotices id={now.id} view={shared.view} names={shared.names} locked={shared.locked} />
          <PartView part={now} {...shared} />
        </article>
      </div>
    </NoteContext.Provider>
  );
}
