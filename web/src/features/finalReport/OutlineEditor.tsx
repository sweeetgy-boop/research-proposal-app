/** 목차 — AI 가 제안한 장·절을 사람이 고치고 [이 목차로 쓰기]를 눌러야 쓰기가 시작된다.
 *  규칙(서론·결론의 자리, 절의 수 …)은 서버가 보고 까닭을 말한다. 뺀 자리의 자료는 "쓰지 않는 자료"에 남는다. */
import * as React from "react";
import { ArrowDown, ArrowUp, FolderInput, Plus, Sparkles, Trash2 } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { type Outline, type OwnView, useConfirmOutline, useJobAction, useOutline, useProposeOutline } from "./api";
import {
  addChapter,
  addSection,
  type Draft,
  type DraftChapter,
  type DraftSection,
  draftOf,
  editChapter,
  editSection,
  looseObjects,
  moved,
  placeObject,
  placeUnit,
  planOf,
  PRACTICAL,
  removeSpot,
  sameOutline,
  spotOfObject,
  spotOfUnit,
  UNUSED,
} from "./model";

type Change = (next: Draft) => void;
type Moving = { kind: "unit" | "object"; id: string };
const FOLLOW = "follow";

/** 옮길 자료가 든 목록 — 제목·쪽·따라가는 표와 그림 */
function Materials({ outline, draft, units, objects = [], onMove }: { outline: Outline; draft: Draft; units: string[]; objects?: string[]; onMove: (m: Moving) => void }) {
  const unitOf = React.useMemo(() => new Map(outline.units.map((u) => [u.id, u])), [outline]);
  const objectOf = React.useMemo(() => new Map(outline.objects.map((o) => [o.id, o])), [outline]);
  const object = (id: string, own: boolean) => {
    const o = objectOf.get(id);
    if (!o) return null;
    const word = o.kind === "table" ? "표" : "그림";
    return (
      <li key={id} className="flex items-center justify-between gap-2 text-xs">
        <span className="min-w-0 break-words text-muted-foreground">
          {word} — <UntrustedText text={o.title || "제목 없음"} />
          {o.page ? ` · ${o.page}쪽` : ""}
          {own ? " · 따로 둠" : ""}
        </span>
        <Button variant="ghost" size="sm" className="shrink-0" onClick={() => onMove({ kind: "object", id })} aria-label={`${word} 옮기기 — ${o.title || "제목 없음"}`}>
          옮기기
        </Button>
      </li>
    );
  };
  return (
    <ul className="space-y-1.5">
      {units.map((id) => {
        const u = unitOf.get(id);
        if (!u) return null;
        const follow = u.objects.filter((o) => spotOfObject(draft, o) === null);
        return (
          <li key={id} className="rounded-md bg-muted/50 px-2.5 py-1.5">
            <div className="flex items-center justify-between gap-2">
              <p className="min-w-0 break-words text-sm">
                <UntrustedText text={[...u.path, u.title].join(" › ")} />
                <span className="text-xs text-muted-foreground">{u.page ? ` · ${u.page}쪽` : ""}</span>
              </p>
              <Button variant="ghost" size="sm" className="shrink-0" onClick={() => onMove({ kind: "unit", id })} aria-label={`자료 옮기기 — ${u.title}`}>
                <FolderInput aria-hidden="true" />
                옮기기
              </Button>
            </div>
            {follow.length > 0 && <ul className="pl-3">{follow.map((o) => object(o, false))}</ul>}
          </li>
        );
      })}
      {objects.map((o) => object(o, true))}
    </ul>
  );
}

/** 옮길 곳을 고르는 창 — 자료마다 긴 선택 상자를 그리지 않게 하나만 둔다 */
function MoveDialog({ moving, draft, onChange, onClose }: { moving: Moving | null; draft: Draft; onChange: Change; onClose: () => void }) {
  const id = React.useId();
  const [to, setTo] = React.useState("");
  const now = !moving ? "" : moving.kind === "unit" ? (spotOfUnit(draft, moving.id) ?? "") : (spotOfObject(draft, moving.id) ?? FOLLOW);
  React.useEffect(() => setTo(now), [now, moving]);
  const go = () => {
    if (moving && to) onChange(moving.kind === "unit" ? placeUnit(draft, moving.id, to) : placeObject(draft, moving.id, to === FOLLOW ? null : to));
    onClose();
  };
  return (
    <Dialog
      open={moving !== null}
      onClose={onClose}
      title={moving?.kind === "object" ? "표·그림을 둘 곳" : "자료를 둘 곳"}
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            그만두기
          </Button>
          <Button onClick={go} disabled={!to}>
            여기로 옮기기
          </Button>
        </>
      }
    >
      <Label htmlFor={id}>자리</Label>
      <Select id={id} value={to} onChange={(e) => setTo(e.target.value)}>
        {!to && <option value="">고르십시오</option>}
        {moving?.kind === "object" && <option value={FOLLOW}>원래 자료를 따라감</option>}
        {draft.chapters.map((c) => (
          <optgroup key={c.key} label={c.title || "(이름 없는 장)"}>
            {c.sections.map((s) => (
              <option key={s.key} value={s.key}>
                {s.title || "(이름 없는 절)"}
              </option>
            ))}
          </optgroup>
        ))}
        {moving?.kind === "unit" && (
          <optgroup label="그 밖">
            {draft.appendices.map((a) => (
              <option key={a.key} value={a.key}>
                부록 — {a.title || "(이름 없는 부록)"}
              </option>
            ))}
            <option value={PRACTICAL}>실용화 추진제안서</option>
            <option value={UNUSED}>쓰지 않음</option>
          </optgroup>
        )}
      </Select>
    </Dialog>
  );
}

function Movers({ name, first, last, fixed, onStep, onRemove }: { name: string; first: boolean; last: boolean; fixed: boolean; onStep: (step: -1 | 1) => void; onRemove: () => void }) {
  if (fixed) return null;
  return (
    <div className="flex shrink-0">
      <Button variant="ghost" size="icon" disabled={first} onClick={() => onStep(-1)} aria-label={`위로 — ${name}`}>
        <ArrowUp aria-hidden="true" />
      </Button>
      <Button variant="ghost" size="icon" disabled={last} onClick={() => onStep(1)} aria-label={`아래로 — ${name}`}>
        <ArrowDown aria-hidden="true" />
      </Button>
      <Button variant="ghost" size="icon" onClick={onRemove} aria-label={`빼기 — ${name}`}>
        <Trash2 aria-hidden="true" />
      </Button>
    </div>
  );
}

function SectionRow(props: { outline: Outline; draft: Draft; chapter: DraftChapter; section: DraftSection; index: number; onChange: Change; onMove: (m: Moving) => void }) {
  const { outline, draft, chapter, section, index, onChange, onMove } = props;
  const fixed = chapter.role === "intro";
  const name = section.title || "이름 없는 절";
  const count = section.units.length;
  return (
    <li className="space-y-1.5 border-l-2 pl-3" data-testid="outline-section">
      <div className="flex flex-wrap items-center gap-1.5">
        <Input
          className="min-w-0 flex-1 basis-44"
          value={section.title}
          readOnly={fixed}
          aria-label={`절 이름 — ${chapter.title || "이름 없는 장"} ${index + 1}`}
          onChange={(e) => onChange(editSection(draft, section.key, { title: e.target.value }))}
        />
        {!fixed && (
          <Select className="w-24" value={section.level} aria-label={`단계 — ${name}`} onChange={(e) => onChange(editSection(draft, section.key, { level: Number(e.target.value) }))}>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}단계
              </option>
            ))}
          </Select>
        )}
        <Movers
          name={name}
          fixed={fixed}
          first={index === 0}
          last={index === chapter.sections.length - 1}
          onStep={(step) => onChange(editChapter(draft, chapter.key, (c) => ({ ...c, sections: moved(c.sections, index, step) })))}
          onRemove={() => onChange(removeSpot(draft, section.key))}
        />
      </div>
      {count + section.objects.length === 0 ? (
        <p className="text-xs text-muted-foreground">쓸 자료가 없습니다.</p>
      ) : (
        <details>
          <summary className="min-h-8 cursor-pointer py-1 text-xs text-muted-foreground">쓸 자료 {count}곳 보기</summary>
          <Materials outline={outline} draft={draft} units={section.units} objects={section.objects} onMove={onMove} />
        </details>
      )}
    </li>
  );
}

function Plan({ outline, draft, onChange }: { outline: Outline; draft: Draft; onChange: Change }) {
  const [moving, setMoving] = React.useState<Moving | null>(null);
  const loose = looseObjects(draft, outline);
  const list = { outline, draft, onMove: setMoving };
  return (
    <div className="space-y-3">
      <ol className="space-y-3" aria-label="목차">
        {draft.chapters.map((c, i) => {
          const fixed = c.role !== "body";
          const name = c.title || "이름 없는 장";
          return (
            <li key={c.key} className="space-y-2.5 rounded-lg border p-3" data-testid="outline-chapter">
              <div className="flex flex-wrap items-center gap-1.5">
                <Input
                  className="min-w-0 flex-1 basis-44 font-semibold"
                  value={c.title}
                  readOnly={fixed}
                  aria-label={`장 이름 ${i + 1}`}
                  onChange={(e) => onChange(editChapter(draft, c.key, (x) => ({ ...x, title: e.target.value })))}
                />
                <Movers
                  name={name}
                  fixed={fixed}
                  first={draft.chapters[i - 1]?.role !== "body"}
                  last={draft.chapters[i + 1]?.role !== "body"}
                  onStep={(step) => onChange({ ...draft, chapters: moved(draft.chapters, i, step) })}
                  onRemove={() => onChange(removeSpot(draft, c.key))}
                />
              </div>
              <ol className="space-y-2.5" aria-label={`${name}의 절`}>
                {c.sections.map((s, n) => (
                  <SectionRow key={s.key} {...list} chapter={c} section={s} index={n} onChange={onChange} />
                ))}
              </ol>
              <Button variant="ghost" size="sm" onClick={() => onChange(addSection(draft, c.key))} aria-label={`절 더하기 — ${name}`}>
                <Plus aria-hidden="true" />절 더하기
              </Button>
            </li>
          );
        })}
      </ol>
      <Button variant="outline" size="sm" onClick={() => onChange(addChapter(draft))}>
        <Plus aria-hidden="true" />장 더하기
      </Button>
      {draft.practical.length > 0 && (
        <section className="space-y-1.5 rounded-lg border p-3">
          <h3 className="text-sm font-semibold">실용화 추진제안서에 쓸 자료</h3>
          <Materials {...list} units={draft.practical} />
        </section>
      )}
      {draft.appendices.map((a, i) => (
        <section key={a.key} className="space-y-1.5 rounded-lg border p-3" aria-label={`부록 — ${a.title}`}>
          <div className="flex flex-wrap items-center gap-1.5">
            <Input
              className="min-w-0 flex-1 basis-44"
              value={a.title}
              aria-label={`부록 이름 ${i + 1}`}
              onChange={(e) => onChange({ ...draft, appendices: draft.appendices.map((x) => (x.key === a.key ? { ...x, title: e.target.value } : x)) })}
            />
            <Movers
              name={a.title || "부록"}
              fixed={false}
              first={i === 0}
              last={i === draft.appendices.length - 1}
              onStep={(step) => onChange({ ...draft, appendices: moved(draft.appendices, i, step) })}
              onRemove={() => onChange(removeSpot(draft, a.key))}
            />
          </div>
          <Materials {...list} units={a.units} />
        </section>
      ))}
      <section className="space-y-1.5 rounded-lg border border-dashed p-3" data-testid="unused">
        <h3 className="text-sm font-semibold">어디에도 들어가지 않은 자료</h3>
        {draft.unused.length + loose.length === 0 ? (
          <p className="text-sm text-muted-foreground">없습니다.</p>
        ) : (
          <Materials {...list} units={draft.unused} objects={loose} />
        )}
      </section>
      <MoveDialog moving={moving} draft={draft} onChange={onChange} onClose={() => setMoving(null)} />
    </div>
  );
}

export function OutlineEditor({ view, locked, onStarted }: { view: OwnView; locked: boolean; onStarted: () => void }) {
  const query = useOutline(view.doc_id, view.sources.length > 0);
  const propose = useProposeOutline(view.doc_id);
  const confirm = useConfirmOutline(view.doc_id);
  const job = useJobAction(view.doc_id);
  const latest = query.data;
  // 고치는 동안의 바탕. 다른 칸을 저장해 버전만 오른 것이면 고치던 목차를 그대로 둔다
  const [base, setBase] = React.useState<Outline | null>(null);
  const [edited, setEdited] = React.useState<Draft | null>(null);
  const [asking, setAsking] = React.useState(false);
  const changedElsewhere = !!(edited && base && latest && !sameOutline(base, latest));
  const outline = edited && base ? base : latest;
  const draft = edited ?? (outline ? draftOf(outline) : null);

  const change: Change = (next) => {
    if (!edited && latest) setBase(latest);
    setEdited(next);
  };
  const reload = () => {
    setEdited(null);
    setBase(null);
    confirm.reset();
  };
  const ask = async () => {
    setAsking(false);
    if (await propose.run()) reload();
  };
  const save = async (write: boolean) => {
    if (!draft || !latest) return;
    try {
      await confirm.mutateAsync({ base_version: latest.version, plan: planOf(draft) });
      reload();
      if (write) {
        await job.mutateAsync({ do: "write" });
        onStarted();
      }
    } catch {
      /* 까닭은 아래 안내에 보인다 */
    }
  };
  if (view.sources.length === 0) return <p className="text-sm text-muted-foreground">자료를 올리면 목차를 만들 수 있습니다.</p>;
  const busy = locked || propose.pending || confirm.isPending || job.isPending;
  return (
    <div className="space-y-3">
      <ProblemBanner error={query.error} onRetry={() => void query.refetch()} />
      {query.isLoading && <SkeletonBlock className="h-32" />}
      <div className="flex flex-wrap items-center gap-2">
        <Button variant={draft ? "outline" : "default"} disabled={busy} onClick={() => (edited || view.outline_ready ? setAsking(true) : void ask())}>
          <Sparkles aria-hidden="true" />
          {draft ? "목차 다시 제안받기" : "AI에게 목차 제안받기"}
        </Button>
        {asking && (
          <span role="alertdialog" aria-label="목차 다시 제안받기 확인" className="flex flex-wrap items-center gap-2 text-sm">
            지금 목차가 새 제안으로 바뀝니다.
            <Button size="sm" variant="destructive" onClick={() => void ask()}>
              바꾸기
            </Button>
            <Button size="sm" variant="outline" onClick={() => setAsking(false)}>
              그대로 두기
            </Button>
          </span>
        )}
      </div>
      <AiWaiting pending={propose.pending} elapsed={propose.elapsed} onCancel={propose.cancel} what="목차 제안" />
      <AiCancelledNote show={propose.cancelled} />
      <ProblemBanner error={propose.error} />
      {locked && <p className="text-sm text-muted-foreground">쓰는 동안에는 목차를 바꿀 수 없습니다.</p>}
      {changedElsewhere && (
        <div role="alert" className="flex flex-wrap items-center gap-2 rounded-lg border border-warning/40 bg-apricot/40 px-3 py-2 text-sm">
          자료나 목차가 바뀌었습니다. 새 목차를 불러오면 여기서 고치던 것은 사라집니다.
          <Button size="sm" variant="outline" onClick={reload}>
            새 목차 불러오기
          </Button>
        </div>
      )}
      {draft && outline && (
        <>
          {outline.plan?.note && <UntrustedText as="p" className="text-sm" text={outline.plan.note} />}
          <p className="text-sm text-muted-foreground">
            서론과 결론의 자리, 서론의 절 이름은 정해져 있습니다. 장·절 번호는 정한 뒤에 자동으로 붙습니다. 표와 그림은 원래 있던 자료를 따라갑니다.
          </p>
          {view.outline_ready && (
            <p className="text-sm">목차를 다시 정해도 직접 고친 글은 지워지지 않습니다. 자리가 없어진 글은 "목차를 바꾸면서 자리를 잃은 글"에 남습니다.</p>
          )}
          <fieldset disabled={busy || changedElsewhere} className="min-w-0">
            <legend className="sr-only">목차 고치기</legend>
            <Plan outline={outline} draft={draft} onChange={change} />
          </fieldset>
          <ProblemBanner error={confirm.error ?? job.error} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || changedElsewhere} onClick={() => void save(true)}>
              이 목차로 쓰기
            </Button>
            <Button variant="outline" disabled={busy || changedElsewhere || (!edited && view.outline_ready)} onClick={() => void save(false)}>
              목차만 저장
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
