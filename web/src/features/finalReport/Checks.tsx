/** 다 쓴 뒤 확인할 것 — 확인할 숫자, 찾은 값, 못 옮긴 것, 출처 없는 문단. 앱이 미리 고르지 않는다. */
import * as React from "react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { useToast } from "@/components/ui/toast";
import { Ask } from "./Ask";
import { checkCitations, type CheckResult, type Conflict, type Displaced, type FoundValue, type Missing, type OwnView, useAcceptFound, useChooseNumber, useDropDisplaced, useJobAction } from "./api";
import { EditHere } from "./EditHere";
import { focusOn, focusSoon, useNextFocus } from "./focus";
import { MISSING_LABEL, missingGroups, type Names, objectName, placeName, titleName, titleNote, titlePlace } from "./model";
import type { Opened } from "./SourcePane";

interface Props {
  view: OwnView;
  names: Names;
  locked: boolean;
  onSource: (opened: Opened) => void;
  onPlace: (id: string) => void;
}
const LOCKED = "쓰는 동안에는 고를 수 없습니다.";

function Box({ title, note, children, id }: { title: string; note?: string; id: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`check-${id}`} data-testid={`check-${id}`} className="space-y-2 rounded-lg border p-3">
      <h3 id={`check-${id}`} tabIndex={-1} className="text-base font-semibold">
        {title}
      </h3>
      {note && <p className="text-sm text-muted-foreground">{note}</p>}
      {children}
    </section>
  );
}

const LINK = "inline-block min-h-8 break-words py-1 text-left text-xs text-primary-soft-foreground underline underline-offset-2";

const FEW = 5;
/** 고른 숫자로 바뀌지 않고 남은 자리 — 어느 장·절의 어느 문장인지. 자리를 누르면 그 문단으로 간다 */
function LeftPlaces({ c, view, locked, onPlace }: { c: Conflict } & Pick<Props, "view" | "locked" | "onPlace">) {
  const [all, setAll] = React.useState(false);
  const left = c.left ?? [];
  if (left.length === 0) return null;
  const title = `left-${c.id}`;
  return (
    <div className="space-y-1 rounded-md border border-warning/60 px-3 py-2 text-sm" data-testid={title}>
      <p id={title} className="font-medium">
        {c.chosen === null ? "전에 고른 숫자가 남은 곳" : "고른 숫자로 바뀌지 않은 곳"} {left.length}곳
      </p>
      <p className="text-xs text-muted-foreground">
        {view.numbers_pending > 0 ? "먼저 아래 [고른 숫자로 다시 쓰기]를 눌러 주십시오." : "다시 쓰기로는 바꿀 수 없는 곳입니다. 그 문단에서 직접 고치거나 확인해 주십시오."}
      </p>
      <ul aria-labelledby={title} className="divide-y">
        {(all ? left : left.slice(0, FEW)).map((x, i) => (
          <li key={i} className="space-y-0.5 py-2">
            <button type="button" className="min-h-8 break-words text-left text-xs underline underline-offset-2" onClick={() => onPlace(x.paragraph)}>
              <UntrustedText text={[x.chapter, x.section].filter(Boolean).join(" — ") || "그 문단으로"} />
            </button>
            {x.sentence.trim() ? <UntrustedText as="p" className="break-words" text={x.sentence} /> : <p className="text-muted-foreground">이 자리가 비어 있습니다.</p>}
            {view.numbers_pending === 0 && <EditHere view={view} at={x.paragraph} name={x.sentence.slice(0, 40) || "비어 있는 자리"} locked={locked} />}
            {(x.chosen || x.value) && (
              <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={[x.chosen && `고른 값 ${x.chosen}`, x.value && `남은 값 ${x.value}`].filter(Boolean).join(" · ")} />
            )}
          </li>
        ))}
      </ul>
      {!all && left.length > FEW && (
        <Button variant="ghost" size="sm" onClick={() => setAll(true)}>
          나머지 {left.length - FEW}곳 보기
        </Button>
      )}
    </div>
  );
}

/** 표·그림과 제목에 남은 고르지 않은 숫자 — [고른 숫자로 다시 쓰기]가 고치지 않는다. 안내 글은 서버의 것이다 */
function OutsideText({ view, names, locked, onPlace }: Pick<Props, "view" | "names" | "locked" | "onPlace">) {
  const titles = view.title_notices ?? [];
  const objects = new Map<string, string[]>();
  for (const n of view.object_notices ?? []) objects.set(n.id, [...(objects.get(n.id) ?? []), n.text]);
  if (titles.length === 0 && objects.size === 0) return null;
  const place = (id: string, name: string) => (
    <button type="button" className="min-h-8 break-words text-left text-xs underline underline-offset-2" onClick={() => onPlace(id)}>
      <UntrustedText text={name} />
    </button>
  );
  return (
    <div className="space-y-3 rounded-md border border-warning/60 px-3 py-2 text-sm" data-testid="outside-text">
      {titles.length > 0 && (
        <div>
          <p id="left-titles" className="font-medium">고르지 않은 숫자가 든 제목 {titles.length}곳</p>
          <p className="text-xs text-muted-foreground">앱이 제목을 바꾸지 않습니다. 직접 고쳐 주십시오.</p>
          <ul aria-labelledby="left-titles" className="divide-y">
            {titles.map((t, i) => (
              <li key={i} className="py-1">
                {place(t.id, titleName(t.id, view, names))}
                <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={titleNote(t)} />
                <EditHere view={view} at={titlePlace(t.id)} name={titleName(t.id, view, names)} locked={locked} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {objects.size > 0 && (
        <div>
          <p id="left-objects" className="font-medium">고르지 않은 숫자가 든 표·그림 {objects.size}개</p>
          <p className="text-xs text-muted-foreground">원문의 표와 그림은 바꾸지 않습니다. 아래 안내가 한글 파일의 표·그림 밑에도 들어갑니다.</p>
          <ul aria-labelledby="left-objects" className="divide-y">
            {[...objects].map(([id, texts]) => (
              <li key={id} className="py-1">
                {place(id, objectName(id, names))}
                {texts.map((t, i) => (
                  <UntrustedText key={i} as="p" className="break-words text-xs text-muted-foreground" text={t} />
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** 화살표로 옮기는 동안에는 저장하지 않는다 — [이 숫자로]나 Enter 로 정한다 */
function ConflictRow({ c, view, locked, onSource, onPlace }: { c: Conflict } & Props) {
  const choose = useChooseNumber(view.doc_id);
  const [marked, setMarked] = React.useState<string | null>(null);
  const chosen = marked ?? c.chosen;
  const ready = !locked && !choose.isPending && chosen !== null && chosen !== c.chosen;
  const row = `number-${c.id}`;
  const pick = (value: string | null) =>
    choose.mutate(
      { number: c.id, base_version: view.version, value },
      {
        onSuccess: () => {
          setMarked(null);
          focusOn(row);
        },
      },
    );
  return (
    <li id={row} tabIndex={-1} className="py-3">
      <fieldset
        className="min-w-0 space-y-2"
        onKeyDown={(e) => {
          if (e.key !== "Enter" || !(e.target instanceof HTMLInputElement)) return;
          e.preventDefault();
          if (ready) pick(chosen);
        }}
      >
        <legend className="break-words text-sm font-medium">
          <UntrustedText text={c.item} />
          {!c.sure && <span className="ml-1 text-xs font-normal text-muted-foreground">같은 항목인지 확인해 주십시오</span>}
        </legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {c.sides.map((s) => (
            <div key={s.value} className="rounded-md border px-3 py-2">
              <label className="flex min-h-9 cursor-pointer items-center gap-2 font-semibold">
                <input
                  type="radio"
                  className="size-4"
                  name={`${view.doc_id}-${c.id}`}
                  disabled={locked || choose.isPending}
                  checked={chosen === s.value}
                  onChange={() => setMarked(s.value)}
                />
                <UntrustedText text={s.value} />
              </label>
              <button type="button" className={LINK} aria-label={`원문 보기 ${s.value} ${s.note}`} onClick={() => onSource({ title: s.note, refs: s.refs })}>
                {s.note || "원문 보기"}
              </button>
            </div>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Button variant="outline" size="sm" disabled={!ready} onClick={() => pick(chosen)} aria-label={`이 숫자로 — ${c.item}`}>
            이 숫자로
          </Button>
          <span role="status">
            {marked !== null && marked !== c.chosen ? "아직 정하지 않았습니다. [이 숫자로]를 눌러 주십시오." : c.chosen === null ? "" : c.applied ? "본문에 들어갔습니다." : "아직 본문에 들어가지 않았습니다."}
          </span>
          {c.chosen !== null && (
            <Button variant="ghost" size="sm" disabled={locked || choose.isPending} onClick={() => pick(null)} aria-label={`고르지 않음으로 — ${c.item}`}>
              고르지 않음으로
            </Button>
          )}
        </div>
      </fieldset>
      <LeftPlaces c={c} view={view} locked={locked} onPlace={onPlace} />
      <ProblemBanner error={choose.error} />
    </li>
  );
}

function Numbers(props: Props) {
  const { view, locked } = props;
  const job = useJobAction(view.doc_id);
  const none = view.number_conflicts.length === 0;
  // 자료를 빼 다른 숫자가 없어졌어도 비워 둔 자리는 다시 써야 채워진다
  if (none && view.numbers_pending === 0 && !view.title_notices?.length && !view.object_notices?.length) return <p className="text-sm text-muted-foreground">자료끼리 다른 숫자를 찾지 못했습니다.</p>;
  return (
    <>
      {locked && <p className="text-sm">{LOCKED}</p>}
      <ul className="divide-y">
        {view.number_conflicts.map((c) => (
          <ConflictRow key={c.id} c={c} {...props} />
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <Button disabled={locked || job.isPending || view.numbers_pending === 0} onClick={() => job.mutate({ do: "numbers" })}>
          고른 숫자로 다시 쓰기
        </Button>
        {view.numbers_pending > 0 && <span className="text-sm">다시 쓰거나 살펴볼 문단 {view.numbers_pending}곳</span>}
      </div>
      <ProblemBanner error={job.error} />
      <OutsideText {...props} />
    </>
  );
}

function Found({ view, locked, onSource }: Props) {
  const accept = useAcceptFound(view.doc_id);
  const [chosen, setChosen] = React.useState<string[]>([]);
  const groups = new Map<string, FoundValue[]>();
  for (const f of view.found) groups.set(f.label, [...(groups.get(f.label) ?? []), f]);
  const front = view.report.front as unknown as Record<string, unknown>;
  // 자료를 빼면 찾은 값도 사라진다 — 없어진 번호를 보내지 않는다
  const picked = chosen.filter((id) => view.found.some((f) => f.id === id));
  if (view.found.length === 0) return <p className="text-sm text-muted-foreground">자료에서 찾은 값이 없습니다. 빈칸으로 둡니다.</p>;
  return (
    <>
      {locked && <p className="text-sm">{LOCKED}</p>}
      {[...groups].map(([label, items]) => {
        const now = front[items[0]!.key];
        return (
          <fieldset key={label} className="min-w-0 space-y-1">
            <legend className="text-sm font-medium">{label}</legend>
            {typeof now === "string" && <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={`지금 적힌 값: ${now || "(빈칸)"}`} />}
            {items.map((f) => (
              <div key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <label className="flex min-h-9 min-w-0 cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-4 shrink-0"
                    disabled={locked || accept.isPending}
                    checked={picked.includes(f.id)}
                    onChange={(e) => setChosen(e.target.checked ? [...picked, f.id] : picked.filter((x) => x !== f.id))}
                  />
                  <UntrustedText className="min-w-0 break-words" text={f.role && f.role !== label ? `${f.role} — ${f.value}` : f.value} />
                </label>
                <button
                  type="button"
                  className={LINK}
                  aria-label={`원문 보기 ${f.value} ${f.note}`}
                  onClick={() => onSource({ title: f.note, refs: [f.ref] })}
                >
                  {f.note}
                </button>
              </div>
            ))}
          </fieldset>
        );
      })}
      <Button disabled={locked || accept.isPending || picked.length === 0} onClick={() => accept.mutate({ base_version: view.version, accept: picked }, {
            onSuccess: () => {
              setChosen([]);
              focusSoon("check-found");
            },
          })}>
        고른 값 넣기
      </Button>
      <ProblemBanner error={accept.error} />
    </>
  );
}

function MissingList({ view, names, items, onSource, onPlace }: { items: Missing[] } & Omit<Props, "locked">) {
  return (
    <ul className="divide-y">
      {items.map((m, i) => {
        const place = placeName(m.where, view, names);
        const { source, block } = m;
        return (
          <li key={i} className="space-y-0.5 py-2 text-sm">
            <p className="break-words">
              <UntrustedText className="font-medium" text={m.name || MISSING_LABEL[m.kind]} />
            </p>
            <UntrustedText as="p" className="break-words text-muted-foreground" text={m.reason} />
            <p className="flex flex-wrap gap-x-3 text-xs">
              {place && (
                <button type="button" className="min-h-8 break-words text-left underline underline-offset-2" onClick={() => onPlace(m.where)}>
                  {place}
                </button>
              )}
              {source && block && (
                <button
                  type="button"
                  className="min-h-8 underline underline-offset-2"
                  onClick={() => onSource({ title: m.name, refs: [{ source, block, page: null, heading: null }] })}
                  aria-label={`원문 보기 ${m.name}`}
                >
                  원문 보기
                </button>
              )}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

function Citations({ view, names, onPlace }: Props) {
  const [state, setState] = React.useState<{ version: number; result: CheckResult } | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const look = async () => {
    setBusy(true);
    setError(null);
    try {
      setState({ version: view.version, result: await checkCitations(view.doc_id) });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const fresh = state?.version === view.version ? state.result : null;
  const list = (items: CheckResult["unsourced"]) => (
    <ul className="divide-y">
      {items.map((u, i) => (
        <li key={i} className="space-y-0.5 py-2 text-sm">
          <UntrustedText as="p" className="break-words" text={u.text} />
          <button type="button" className="min-h-7 break-words text-left text-xs underline underline-offset-2" onClick={() => onPlace(u.paragraph)}>
            {placeName(u.where, view, names) || "본문"} — 자리로 가기
          </button>
        </li>
      ))}
    </ul>
  );
  return (
    <>
      <Button variant="outline" disabled={busy} onClick={() => void look()}>
        {busy ? "점검하는 중…" : "출처 점검하기"}
      </Button>
      <ProblemBanner error={error} />
      {state && !fresh && <p className="text-sm">본문이 바뀌었습니다. 다시 점검해 주십시오.</p>}
      {fresh && (
        <div role="status" className="space-y-2">
          <p className="text-sm font-medium">출처 없는 문단 {fresh.unsourced_count}곳</p>
          {list(fresh.unsourced)}
          <p className="text-sm font-medium">원문과 같은데 인용 표시가 없는 구절 {fresh.copied_count}곳</p>
          {list(fresh.copied)}
          {fresh.mismatched && (
            <>
              <p className="text-sm font-medium">직접 고친 글이 남은 출처와 맞지 않을 수 있는 문단 {fresh.mismatched_count ?? fresh.mismatched.length}곳</p>
              {list(fresh.mismatched)}
            </>
          )}
        </div>
      )}
    </>
  );
}

/** 목차를 바꾸거나 장을 새로 쓰면서 자리를 잃은, 직접 고친 글 — 앱이 지우지 않는다. 지우기는 한 번 더 묻는다 */
function DisplacedRow({ d, view, locked }: { d: Displaced } & Pick<Props, "view" | "locked">) {
  const drop = useDropDisplaced(view.doc_id);
  const { toast } = useToast();
  const [asking, setAsking] = React.useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(d.text);
      toast("글을 복사했습니다.", "success");
    } catch {
      toast("복사하지 못했습니다. 글을 직접 골라 복사하십시오.", "error");
    }
  };
  return (
    <li id={`displaced-${d.id}`} tabIndex={-1} className="space-y-1.5 py-3 text-sm">
      <UntrustedText as="p" className="break-words font-medium" text={d.title} />
      <UntrustedText as="div" className="max-h-60 overflow-auto break-words rounded-md bg-muted/50 px-3 py-2" text={d.text} />
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" onClick={() => void copy()} aria-label={`복사 — ${d.title}`}>
          복사
        </Button>
        {asking ? (
          <Ask
            label="남은 글 지우기 확인"
            yes="정말 지우기"
            disabled={locked || drop.isPending}
            onYes={() => drop.mutate(d.id)}
            onNo={() => {
              setAsking(false);
              focusSoon(`forget-${d.id}`);
            }}
          >
            이 목록에서 사라집니다.
          </Ask>
        ) : (
          <Button id={`forget-${d.id}`} variant="ghost" size="sm" disabled={locked} onClick={() => setAsking(true)} aria-label={`지우기 — ${d.title}`}>
            지우기
          </Button>
        )}
      </div>
      <ProblemBanner error={drop.error} />
    </li>
  );
}

export function Checks(props: Props) {
  const { view } = props;
  useNextFocus(view.displaced.map((d) => `displaced-${d.id}`), "check-numbers");
  return (
    <div className="space-y-3">
      {view.displaced.length > 0 && (
        <Box id="displaced" title="자리를 잃은 글" note="목차를 바꾸거나 장을 새로 쓰면서 본문에서 빠진, 직접 고친 글과 표입니다. 쓸 글이면 복사해 새 자리에 넣고, 필요 없으면 지워 주십시오.">
          <ul className="divide-y">
            {view.displaced.map((d) => (
              <DisplacedRow key={d.id} d={d} view={view} locked={props.locked} />
            ))}
          </ul>
        </Box>
      )}
      <Box id="numbers" title="확인할 숫자" note="자료마다 숫자가 다른 곳입니다. 고르지 않은 숫자는 새로 쓰는 글에 넣지 않습니다. 고른 것이 바뀌면 [고른 숫자로 다시 쓰기]를 눌러야 본문이 바뀝니다.">
        <Numbers {...props} />
      </Box>
      <Box id="found" title="자료에서 찾은 값" note="맞는 것만 골라 넣어 주십시오. 넣지 않은 칸은 빈칸으로 둡니다.">
        <Found {...props} />
      </Box>
      <Box id="missing" title="옮기지 못한 것과 알림">
        {view.missing.length === 0 && view.broken.length === 0 && <p className="text-sm text-muted-foreground">없습니다.</p>}
        {view.broken.length > 0 && (
          <ul className="space-y-1 text-sm">
            {view.broken.map((b, i) => (
              <li key={i}>
                본문이 가리키는 {b.word}이(가) 없어졌습니다.{" "}
                <button type="button" className="min-h-8 underline underline-offset-2" onClick={() => props.onPlace(b.paragraph)}>
                  자리로 가기
                </button>
              </li>
            ))}
          </ul>
        )}
        {missingGroups(view.missing).map(([kind, items]) => (
          <section key={kind} aria-labelledby={`missing-${kind}`} data-testid={`missing-${kind}`}>
            <h4 id={`missing-${kind}`} className="text-sm font-semibold">
              {MISSING_LABEL[kind]} {items.length}건
            </h4>
            <MissingList {...props} items={items} />
          </section>
        ))}
      </Box>
      <Box id="citations" title="출처 없는 문단" note="수행기준 별지 제38호를 적을 때 볼 곳입니다. 앱은 출처가 있는지만 보고 옳고 그름은 말하지 않습니다.">
        <Citations {...props} />
      </Box>
    </div>
  );
}
