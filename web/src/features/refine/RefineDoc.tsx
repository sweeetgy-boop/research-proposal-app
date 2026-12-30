/** 문서 다듬기 — 항목별 비교 (`/refine/:docId`).
 *  항목마다 원문 | 보완 초안 | 문제 목록, [받아들이기]·[원문 유지]·[직접 고치기]. 받아들인 것만 최종 글(한글 파일)에 든다.
 *  [직접 고치기] 칸은 치는 동안 저장하지 않는다 — [이 글로 저장] 을 누를 때 한 번(base_version 으로 충돌 확인).
 *  올린 글·AI 글은 비신뢰 텍스트 — 글자로만 그린다(UntrustedText). */
import * as React from "react";
import { Link, useParams } from "react-router";
import {
  ArrowLeft,
  Check,
  Download,
  Pencil,
  Sparkles,
  Undo2,
} from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { Button } from "@/components/ui/button";
import { EditorLink } from "@/features/editor/EditorLink";
import { Checkbox } from "@/components/ui/checkbox";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { UntrustedText } from "@/components/UntrustedText";
import { ProblemBanner } from "@/components/ProblemBanner";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { askRating } from "@/features/ratings/ask";
import { cn } from "@/lib/utils";
import {
  downloadRefined,
  type RefineItem,
  type RefineView,
  useDecide,
  useDraftRefine,
  useRefined,
} from "./api";
import { CountLine } from "./RefineList";
import {
  DECISION_LABELS,
  decisionBody,
  MAX_EDIT_CHARS,
  PROBLEM_TONE,
  shownLines,
  splitItems,
  toText,
} from "./model";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

function Lines({ value, empty }: { value: unknown; empty: string }) {
  const lines = shownLines(value);
  if (lines.length === 0)
    return <p className="text-sm italic text-muted-foreground">{empty}</p>;
  return (
    <ul className="space-y-1 text-sm">
      {lines.map((t, i) => (
        <UntrustedText key={i} as="li" text={t} className="break-words" />
      ))}
    </ul>
  );
}

function Problems({ item }: { item: RefineItem }) {
  if (item.problems.length === 0)
    return <p className="text-sm text-muted-foreground">표시한 문제 없음</p>;
  return (
    <ul className="space-y-1.5" aria-label={`${item.title} 문제 목록`}>
      {item.problems.map((p, i) => (
        <li
          key={i}
          className={cn(
            "rounded-md border px-2 py-1.5 text-sm",
            PROBLEM_TONE[p.kind],
          )}
        >
          <span className="mr-1 font-semibold">{p.kind_label}</span>
          {p.sentence !== null && (
            <span className="text-muted-foreground">
              ({p.sentence + 1}번째 문장){" "}
            </span>
          )}
          <span>{p.text}</span>
          {p.excerpt && (
            <UntrustedText
              as="p"
              text={`“${p.excerpt}”`}
              className="mt-0.5 break-words text-xs text-muted-foreground"
            />
          )}
        </li>
      ))}
    </ul>
  );
}

function Editor({
  item,
  pending,
  onSave,
  onCancel,
}: {
  item: RefineItem;
  pending: boolean;
  onSave: (text: string, picked: string[]) => void;
  onCancel: () => void;
}) {
  const id = React.useId();
  const [text, setText] = React.useState(toText(item.final));
  const [picked, setPicked] = React.useState<string[]>(
    Array.isArray(item.final) ? item.final : [],
  );
  return (
    <div
      className="space-y-2 rounded-lg border border-primary/40 p-3"
      data-testid={`editor-${item.key}`}
    >
      {item.kind === "choice" ? (
        <fieldset className="space-y-1.5">
          <legend className="text-sm font-medium">{item.title} — 고르기</legend>
          {item.options.map((o) => (
            <label key={o.key} className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={picked.includes(o.key)}
                onChange={(e) =>
                  setPicked((prev) =>
                    e.target.checked
                      ? [...prev, o.key]
                      : prev.filter((k) => k !== o.key),
                  )
                }
              />
              {o.label}
            </label>
          ))}
        </fieldset>
      ) : (
        <div className="space-y-1.5">
          <Label htmlFor={id}>{item.title} — 직접 고친 글</Label>
          <Textarea
            id={id}
            value={text}
            maxLength={MAX_EDIT_CHARS}
            rows={Math.min(10, Math.max(3, text.split("\n").length + 1))}
            onChange={(e) => setText(e.target.value)}
          />
          {item.kind === "paragraphs" && (
            <p className="text-xs text-muted-foreground">
              한 줄에 한 문장씩 적습니다. [이 글로 저장]을 눌러야 저장됩니다.
            </p>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          disabled={pending}
          onClick={() => onSave(text, picked)}
        >
          {pending ? "저장하는 중…" : "이 글로 저장"}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          취소
        </Button>
      </div>
    </div>
  );
}

function ItemCard({
  item,
  view,
  editing,
  onEditing,
}: {
  item: RefineItem;
  view: RefineView;
  editing: boolean;
  onEditing: (key: string, on: boolean) => void;
}) {
  const decide = useDecide(view.doc.doc_id);
  const setEditing = (on: boolean) => onEditing(item.key, on);
  const send = (
    choice: "accept" | "keep" | "edit" | null,
    text?: string,
    picked?: string[],
  ) =>
    decide.mutate(
      {
        baseVersion: view.doc.version,
        decisions: decisionBody(item, choice, text, picked),
      },
      { onSuccess: () => setEditing(false) },
    );
  const hasDraft = item.draft !== null;
  return (
    <section
      className={cn(card, "space-y-3")}
      aria-labelledby={`item-${item.key}`}
      data-testid={`item-${item.key}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3
          id={`item-${item.key}`}
          className="min-w-0 break-words text-base font-semibold"
        >
          {item.title}
          {item.group && (
            <span className="ml-2 text-xs font-normal text-muted-foreground">
              {item.group}
            </span>
          )}
        </h3>
        {item.decision && (
          <span
            className="rounded-md bg-primary-soft px-2 py-0.5 text-xs font-semibold"
            data-testid="decision"
          >
            {DECISION_LABELS[item.decision]}
          </span>
        )}
      </div>
      <div className="grid gap-3 lg:grid-cols-3">
        <div className="min-w-0 space-y-1">
          <p className="text-xs font-semibold text-muted-foreground">원문</p>
          <Lines value={item.original_shown} empty="(비어 있음)" />
        </div>
        <div className="min-w-0 space-y-1" data-testid="draft">
          <p className="text-xs font-semibold text-muted-foreground">
            보완 초안
          </p>
          {hasDraft ? (
            <Lines value={item.draft} empty="" />
          ) : (
            <p className="text-sm italic text-muted-foreground">
              {item.asked
                ? "쓸 수 있는 AI 초안이 없어 원문을 그대로 둡니다."
                : "초안 없음"}
            </p>
          )}
          {item.draft_dropped > 0 && (
            <p className="text-xs text-muted-foreground">
              원문에 없는 내용이 든 AI 문장 {item.draft_dropped}개를 뺐습니다.
            </p>
          )}
          {item.guide && (
            <p className="rounded-md bg-muted/60 px-2 py-1.5 text-xs">
              {item.guide}
            </p>
          )}
        </div>
        <div className="min-w-0 space-y-1">
          <p className="text-xs font-semibold text-muted-foreground">
            문제 목록
          </p>
          <Problems item={item} />
        </div>
      </div>
      {item.decision === "edit" && (
        <div className="space-y-1 rounded-md border border-dashed p-2">
          <p className="text-xs font-semibold text-muted-foreground">
            최종 글(직접 고침)
          </p>
          <Lines value={item.final_shown} empty="(빈칸)" />
        </div>
      )}
      {editing ? (
        <Editor
          item={item}
          pending={decide.isPending}
          onSave={(text, picked) => send("edit", text, picked)}
          onCancel={() => setEditing(false)}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            disabled={
              !hasDraft || decide.isPending || item.decision === "accept"
            }
            onClick={() => send("accept")}
          >
            <Check aria-hidden="true" />
            받아들이기
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={decide.isPending || item.decision === "keep"}
            onClick={() => send("keep")}
          >
            <Undo2 aria-hidden="true" />
            원문 유지
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={decide.isPending}
            onClick={() => setEditing(true)}
          >
            <Pencil aria-hidden="true" />
            직접 고치기
          </Button>
        </div>
      )}
      <ProblemBanner error={decide.error} />
    </section>
  );
}

function DraftBar({ view }: { view: RefineView }) {
  const draft = useDraftRefine(view.doc.doc_id);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);
  const download = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      const out = await downloadRefined(view.doc.doc_id);
      const url = URL.createObjectURL(out.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = out.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      askRating({ source: "doc", id: view.doc.doc_id });
    } catch (err) {
      setDownloadError(err);
    } finally {
      setDownloading(false);
    }
  };
  const status = view.draft;
  return (
    <section
      className={cn(card, "space-y-3")}
      aria-label="보완 초안과 내려받기"
    >
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          disabled={draft.pending}
          onClick={() => void draft.run()}
        >
          <Sparkles aria-hidden="true" />
          {draft.pending
            ? "AI가 다듬는 중…"
            : status
              ? "보완 초안 다시 받기"
              : "보완 초안 받기"}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={downloading}
          onClick={() => void download()}
        >
          <Download aria-hidden="true" />
          {downloading ? "만드는 중…" : "한글 파일 내려받기"}
        </Button>
      </div>
      <AiWaiting
        pending={draft.pending}
        elapsed={draft.elapsed}
        onCancel={draft.cancel}
        what="AI 보완 초안"
      />
      <AiCancelledNote show={draft.cancelled} />
      <ProblemBanner error={draft.error ?? downloadError} />
      {status && status.status === "ok" && (
        <p
          role="status"
          className="text-sm text-muted-foreground"
          data-testid="draft-status"
        >
          문제가 있는 {status.asked}개 항목에 보완 초안을 받았습니다.
          {status.dropped > 0 &&
            ` 원문에 없는 수치·이름이 든 AI 문장 ${status.dropped}개는 뺐습니다.`}
        </p>
      )}
      {status && status.status !== "ok" && (
        <p
          role="status"
          className="text-sm text-muted-foreground"
          data-testid="draft-status"
        >
          보완 초안을 받지 못했습니다 — {status.reason} 아래 점검 결과는 그대로
          볼 수 있습니다.
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        한글 파일에는 받아들인 초안과 직접 고친 글만 들어가고, 나머지 항목은
        원문 그대로입니다. 성명·연락처·날인·제안일자 칸은 비워 둡니다.
        {view.render_mode !== "template" &&
          " 양식 원본이 없어 같은 항목 구성의 정리본으로 만듭니다."}
      </p>
    </section>
  );
}

export default function RefineDoc() {
  const { docId = "" } = useParams();
  const q = useRefined(docId);
  const view = q.data;
  // 직접 고치는 중인 항목 — 저장하지 않은 글이 있으면 편집 화면으로 가는 단추를 숨긴다
  const [editing, setEditing] = React.useState<ReadonlySet<string>>(new Set());
  const onEditing = React.useCallback(
    (key: string, on: boolean) =>
      setEditing((now) => {
        const next = new Set(now);
        if (on) next.add(key);
        else next.delete(key);
        return next;
      }),
    [],
  );
  useCrumbTitle(view?.doc.title ?? "");
  if (q.isLoading) return <SkeletonBlock className="h-64" />;
  if (!view) return <ProblemBanner error={q.error} />;
  const { flagged, clean } = splitItems(view.items);
  const itemCard = (it: RefineItem) => (
    <ItemCard
      key={it.key}
      item={it}
      view={view}
      editing={editing.has(it.key)}
      onEditing={onEditing}
    />
  );
  return (
    <div className="space-y-4">
      <header className={cn(card, "space-y-2")}>
        <Link
          to="/refine"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:underline"
        >
          <ArrowLeft className="size-4" aria-hidden="true" />
          문서 다듬기
        </Link>
        <Eyebrow>REFINE</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">
          {view.doc.title}
        </h1>
        <p
          className="text-sm text-muted-foreground"
          data-testid="refine-counts"
        >
          <CountLine counts={view.counts} />
        </p>
        {view.not_found.length > 0 && (
          <p className="text-xs text-muted-foreground">
            파일에서 찾지 못한 항목(빈칸으로 둡니다):{" "}
            {view.not_found.join(", ")}
          </p>
        )}
        {view.truncated && (
          <p className="text-xs text-muted-foreground">
            글이 길어 뒷부분은 읽지 않았습니다.
          </p>
        )}
        {editing.size === 0 && <EditorLink docRef={view.doc.doc_id} />}
      </header>
      <section
        className={cn(card, "space-y-2")}
        aria-labelledby="refine-required"
      >
        <h2 id="refine-required" className="text-base font-semibold">
          필수 기재사항(세칙 제13조②)
        </h2>
        <ul
          className="grid gap-1 text-sm sm:grid-cols-2"
          data-testid="refine-required"
        >
          {view.required.map((r) => (
            <li key={r.label} className="flex min-w-0 flex-wrap gap-x-2">
              <span className="font-medium">{r.label}</span>
              <span
                className={
                  r.status === "filled"
                    ? "text-muted-foreground"
                    : "font-semibold text-destructive"
                }
              >
                {r.status_label}
              </span>
              {r.empty_titles.length > 0 && (
                <span className="text-xs text-muted-foreground">
                  ({r.empty_titles.join("·")})
                </span>
              )}
            </li>
          ))}
        </ul>
      </section>
      <DraftBar view={view} />
      <h2 className="text-lg font-semibold">
        문제가 있는 항목 {flagged.length}개
      </h2>
      {flagged.map(itemCard)}
      {clean.length > 0 && (
        <details className={cn(card)}>
          <summary className="cursor-pointer text-sm font-semibold">
            문제를 찾지 못한 항목 {clean.length}개
          </summary>
          <div className="mt-3 space-y-3">
            {clean.map(itemCard)}
          </div>
        </details>
      )}
    </div>
  );
}
