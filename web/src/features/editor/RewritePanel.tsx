/** 고른 문단을 AI 로 고치기 (ADR 0134) — 후보와 원문을 견주어 보고 [적용]한 것만 편집기로 넘긴다. 이 패널은 저장하지 않고
 *  편집기의 글도 바꾸지 않는다: [적용]은 `onApply` 로 넘기기만 한다. 넘겨받은 쪽은 문단의 지금 글이 보낸 글(`sent`)과 다르면
 *  바꾸지 말고 까닭을 글로 돌려준다. */
import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { ApiError } from "@/api/client";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useAiCall } from "@/lib/useAiCall";
import { DiffText } from "./DiffText";
import type { Replacement } from "./passage";
import { paragraphText, rewriteOptions, rewriteOptionsKey, rewritePassage, type NoticeSpot, type PassageChange, type RewriteNotice, type RewriteBody, type RewriteParagraph } from "./rewriteApi";

export interface RewritePassageIn {
  cell: string;
  title: string;
  /** 고른 부분이 걸친 문단 — 글 문단이 아닌 것과 잠긴 문단은 보내지 않는다 */
  blocks: readonly { kind: string; id: string; locked?: boolean }[];
}

export interface RewritePanelProps {
  docRef: string;
  version: number;
  rev: number;
  passage: RewritePassageIn | null;
  /** 적용하지 못했으면 화면에 보일 까닭을 돌려준다 */
  onApply: (cell: string, changes: Replacement[]) => string | void | Promise<string | void>;
  /** 누르는 순간의 고른 문단 — 조합하던 글자까지 담기게. 없으면 `passage` 를 쓴다 */
  settle?: () => Promise<RewritePassageIn | null>;
  /** 보낸 뒤 저장해서 바뀐 문단 번호를 지금 번호로 */
  currentId?: (id: string) => string;
  onClose: () => void;
}

const isText = (b: { kind: string; locked?: boolean }): b is RewriteParagraph => b.kind === "paragraph" && !b.locked;
const textsOf = (p: RewritePassageIn | null) => (p?.blocks ?? []).filter(isText).filter((b) => paragraphText(b).trim());

export default function RewritePanel({ docRef, version, rev, passage, onApply, settle, currentId, onClose }: RewritePanelProps) {
  const uid = React.useId();
  const options = useQuery({ queryKey: rewriteOptionsKey, queryFn: rewriteOptions, staleTime: Infinity, retry: false });
  const ai = useAiCall((body: RewriteBody, signal: AbortSignal) => rewritePassage(docRef, body, signal));
  const [chosen, setChosen] = React.useState("");
  const [wish, setWish] = React.useState("");
  const [asked, setAsked] = React.useState<{ body: RewriteBody; title: string } | null>(null);
  const [off, setOff] = React.useState<ReadonlySet<string>>(new Set());
  const [sideBySide, setSideBySide] = React.useState(false);
  const [refused, setRefused] = React.useState("");
  const result = React.useRef<HTMLHeadingElement>(null);

  const cfg = options.data;
  const action = cfg?.actions.find((a) => a.key === chosen);
  const blocks = textsOf(passage);
  const chars = blocks.reduce((n, b) => n + paragraphText(b).trim().length, 0);
  const tooMuch = !cfg ? "" : blocks.length > cfg.max_paragraphs ? `한 번에 ${cfg.max_paragraphs}개 문단까지 고를 수 있습니다.` : chars > cfg.max_chars ? `고른 글이 너무 깁니다. 한 번에 ${cfg.max_chars}자까지입니다.` : "";
  const canAsk = Boolean(action && blocks.length && !tooMuch && !ai.pending && (!action.instruction || wish.trim()));
  const answer = asked && !ai.pending ? ai.data : undefined;
  const changed = answer?.changes.filter((c) => c.state === "changed") ?? [];
  const picked = changed.filter((c) => !off.has(c.id));

  const send = async (body: RewriteBody, title: string) => {
    setRefused("");
    const before = asked;
    setAsked({ body, title });
    const out = await ai.run(body);
    if (out) setOff(new Set());
    else setAsked(before); // 취소·오류 — 앞서 받은 후보를 그대로 둔다
    window.setTimeout(() => {
      // 고친 글을 패널 맨 위로 — 편집 화면에서는 패널이 자기 안에서 구른다
      result.current?.closest("[data-aside]")?.scrollTo?.({ top: result.current.offsetTop - 12 });
      result.current?.focus({ preventScroll: true });
    }, 0);
  };
  const ask = async () => {
    if (!canAsk || !action) return;
    const from = settle ? await settle() : passage;
    if (!from || !textsOf(from).length) return;
    await send({ base_version: version, base_rev: rev, cell: from.cell, blocks: textsOf(from), action: action.key, instruction: action.instruction ? wish.trim() : "" }, from.title);
  };
  const again = () => {
    if (!asked) return;
    const blocks = asked.body.blocks.map((b) => ({ ...b, id: currentId?.(b.id) ?? b.id }));
    void send({ ...asked.body, blocks, base_version: version, base_rev: rev }, asked.title);
  };
  const apply = async () => {
    if (!answer || !asked) return;
    const sent = new Map(asked.body.blocks.map((b) => [b.id, b]));
    const why = await onApply(answer.cell, picked.flatMap((c) => (sent.has(c.id) ? [{ sent: sent.get(c.id)!, blocks: c.blocks }] : [])));
    setRefused(why || "");
    if (!why) onClose();
  };
  const toggle = (id: string, on: boolean) => {
    const next = new Set(off);
    if (on) next.delete(id);
    else next.add(id);
    setOff(next);
  };

  return (
    <section aria-labelledby={`${uid}-title`} className="min-w-0 space-y-3 rounded-xl border bg-card p-3" data-testid="rewrite-panel">
      <div className="flex items-center justify-between gap-2">
        <h2 id={`${uid}-title`} className="text-base font-semibold">
          AI로 고치기
        </h2>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          그만
        </Button>
      </div>
      <p className="text-xs text-muted-foreground">고른 문단을 다시 쓴 글을 보여 드립니다. [적용]을 누르기 전에는 문서가 바뀌지 않습니다.</p>

      {options.error instanceof ApiError && options.error.status === 404 ? <p className="text-sm">지금은 AI 고치기를 쓰지 않습니다.</p> : <ProblemBanner error={options.error} />}
      {cfg && (
        <>
          <p className="break-words text-sm">
            {blocks.length ? (
              <>
                <span className="font-medium">{passage?.title}</span> — 고른 문단 {blocks.length}개 · {chars}자
              </>
            ) : (
              "고칠 문단에 커서를 두거나 여러 문단을 골라 주십시오."
            )}
          </p>
          {tooMuch && (
            <p role="alert" className="text-sm text-destructive">
              {tooMuch}
            </p>
          )}
          <fieldset className="space-y-2" disabled={ai.pending}>
            <legend className="text-sm font-medium">어떻게 고칠까요?</legend>
            <div className="flex flex-wrap gap-2">
              {cfg.actions.map((a) => (
                <Button key={a.key} type="button" size="sm" variant={a.key === chosen ? "default" : "outline"} aria-pressed={a.key === chosen} aria-describedby={a.key === chosen ? `${uid}-about` : undefined} onClick={() => setChosen(a.key)}>
                  {a.label}
                </Button>
              ))}
            </div>
            {action?.description && (
              <p id={`${uid}-about`} className="text-xs text-muted-foreground">
                {action.description}
              </p>
            )}
            {action?.instruction && (
              <div className="space-y-1">
                <Label htmlFor={`${uid}-wish`}>고칠 방법</Label>
                <Textarea id={`${uid}-wish`} rows={3} maxLength={cfg.max_instruction_chars} value={wish} onChange={(e) => setWish(e.target.value)} aria-describedby={`${uid}-count`} placeholder="예: 두 문장으로 나누고 첫 문장에 목적을 적어 주세요." />
                <p id={`${uid}-count`} className="text-xs text-muted-foreground">
                  {wish.length} / {cfg.max_instruction_chars}자 · 여기에 적은 수와 이름은 고친 글에 쓰일 수 있습니다.
                </p>
              </div>
            )}
          </fieldset>
          <Button type="button" disabled={!canAsk} onClick={() => void ask()}>
            <Sparkles aria-hidden="true" />
            고친 글 받기
          </Button>
        </>
      )}

      <AiWaiting pending={ai.pending} elapsed={ai.elapsed} onCancel={ai.cancel} what="AI 고치기" />
      <AiCancelledNote show={ai.cancelled} />
      <ProblemBanner error={ai.error} />

      {answer && asked && (
        <div className="space-y-3" data-testid="rewrite-result">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 ref={result} tabIndex={-1} className="text-sm font-semibold outline-none">
              {asked.title} — {answer.status === "ok" ? "고친 글" : "고친 글이 없습니다"}
            </h3>
            {changed.length > 0 && (
              <div role="group" aria-label="보는 방법" className="flex gap-1">
                <Button type="button" size="sm" variant={sideBySide ? "outline" : "secondary"} aria-pressed={!sideBySide} onClick={() => setSideBySide(false)}>
                  차이 보기
                </Button>
                <Button type="button" size="sm" variant={sideBySide ? "secondary" : "outline"} aria-pressed={sideBySide} onClick={() => setSideBySide(true)}>
                  나란히 보기
                </Button>
              </div>
            )}
          </div>
          {answer.message && <p className="text-sm">{answer.message}</p>}
          {answer.notes.length > 0 && (
            <ul aria-label="요청에 대한 안내" className="space-y-1 text-sm" data-testid="rewrite-notes">
              {answer.notes.map((x) => (
                <li key={x} className="break-words">
                  {x}
                </li>
              ))}
            </ul>
          )}
          <ol className="space-y-3">
            {answer.changes.map((c, i) => (
              <Change key={c.id} change={c} n={i + 1} many={answer.changes.length > 1} sideBySide={sideBySide} on={!off.has(c.id)} onToggle={(on) => toggle(c.id, on)} />
            ))}
          </ol>
          {refused && (
            <p role="alert" className="text-sm text-destructive">
              {refused}
            </p>
          )}
          <div className="sticky bottom-0 flex flex-wrap gap-2 bg-card py-2">
            {changed.length > 0 && (
              <Button type="button" disabled={picked.length === 0} onClick={() => void apply()}>
                적용{changed.length > 1 ? ` (${picked.length}개 문단)` : ""}
              </Button>
            )}
            <Button type="button" variant="outline" onClick={again}>
              다시
            </Button>
            <Button type="button" variant="ghost" onClick={onClose}>
              그만
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}

function Change({ change, n, many, sideBySide, on, onToggle }: { change: PassageChange; n: number; many: boolean; sideBySide: boolean; on: boolean; onToggle: (on: boolean) => void }) {
  const name = many ? `문단 ${n}` : "고친 글";
  return (
    <li className="min-w-0 space-y-2 rounded-lg border p-2.5" data-testid="rewrite-change">
      {many &&
        (change.state === "changed" ? (
          <label className="flex items-center gap-2 text-sm font-medium">
            <Checkbox checked={on} onChange={(e) => onToggle(e.target.checked)} />
            {name} 적용
          </label>
        ) : (
          <p className="text-sm font-medium">{name} — 원래 글을 그대로 둡니다</p>
        ))}
      {change.state !== "changed" ? (
        <p className="whitespace-pre-wrap break-words text-sm text-muted-foreground">{change.before}</p>
      ) : sideBySide ? (
        <div className="grid gap-2 sm:grid-cols-2">
          <Side label="원래 글">
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed">{change.before}</p>
          </Side>
          <Side label="고친 글">
            {change.blocks.map((b) => (
              <p key={b.id} className="whitespace-pre-wrap break-words text-sm leading-relaxed">
                {b.runs.map((r, i) => (r.bold ? <strong key={i}>{r.text}</strong> : <span key={i}>{r.text}</span>))}
              </p>
            ))}
          </Side>
        </div>
      ) : (
        <DiffText parts={change.diff} />
      )}
      <Notices label="확인할 것" id="rewrite-notices" rows={change.notices.filter((x) => x.level !== "faint")} />
      <Notices label="말만 달라진 곳" id="rewrite-faint" faint rows={change.notices.filter((x) => x.level === "faint")} />
      {change.dropped.length > 0 && (
        <div className="text-xs">
          <p className="font-semibold">받아들이지 않은 문장 {change.dropped.length}개</p>
          <ul className="mt-1 space-y-1" data-testid="rewrite-dropped">
            {change.dropped.map((d, i) => (
              <li key={i} className="break-words">
                <span className="text-muted-foreground">“{d.text}”</span> — {d.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </li>
  );
}

/** 한 단계의 알림 — 단계는 서버가 준 것이다. 옅은 표시도 접어 두지 않는다 */
function Notices({ label, id, rows, faint = false }: { label: string; id: string; rows: RewriteNotice[]; faint?: boolean }) {
  if (rows.length === 0) return null;
  return (
    <div className={faint ? "text-xs text-muted-foreground" : "text-xs"}>
      {faint && <p>{label}</p>}
      <ul aria-label={label} className="space-y-0.5" data-testid={id}>
        {rows.map((x) => (
          <li key={x.code} className="break-words">
            {!faint && <span className="font-semibold">확인: </span>}
            {x.message}
            {x.items.length > 0 && <span className="font-medium"> {x.items.join(", ")}</span>}
            {x.spots.map((s, i) => (
              <Spot key={i} {...s} />
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** 바뀐 자리를 원래 글과 나란히 */
function Spot({ before, after }: NoticeSpot) {
  const row = (name: string, text: string) => (
    <span className="block">
      <span className="font-medium">{name}</span> {text ? `“${text}”` : "없음"}
    </span>
  );
  return (
    <span className="my-1 block space-y-0.5 border-l-2 pl-2 text-muted-foreground" data-testid="rewrite-spot">
      {row("원래 글", before)}
      {row("고친 글", after)}
    </span>
  );
}

function Side({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1 rounded-md bg-muted/40 p-2">
      <p className="text-xs font-semibold text-muted-foreground">{label}</p>
      {children}
    </div>
  );
}
