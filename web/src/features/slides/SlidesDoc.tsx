/** 보고회 발표자료 — 슬라이드 목록 편집 화면(`/slides/:docId`).
 *  슬라이드마다 근거 항목(어느 문서의 어느 칸)을 보인다. 글머리는 치는 동안 저장하지 않고 [저장] 때만 보낸다 —
 *  근거 문서에 없는 새 수치는 서버가 거절한다(안내 그대로 보인다). [PPTX 내려받기]는 저장한 내용 그대로. */
import * as React from "react";
import { useParams } from "react-router";
import { Download, Plus, Save, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { EditorLink } from "@/features/editor/EditorLink";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Textarea } from "@/components/ui/textarea";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { useCrumbTitle } from "@/app/crumbTitle";
import { cn } from "@/lib/utils";
import { downloadPptx, useSaveSlides, useSlides, type SlideOut, type SlidesView } from "./api";
import { basisLine, changedSlides, draftsOf, isDirty, placeholderShown, type Drafts } from "./model";
import { askRating } from "@/features/ratings/ask";
import { BackLink, card } from "./parts";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function SlideTable({ table }: { table: NonNullable<SlideOut["table"]> }) {
  return (
    <div className="space-y-1">
      <UntrustedText as="p" className="text-xs font-semibold text-muted-foreground" text={table.title} />
      <div className="max-w-full overflow-x-auto rounded-md border">
        <table className="min-w-full text-xs">
          <thead>
            <tr>
              {table.columns.map((c, i) => (
                <th key={i} scope="col" className="border-b px-2 py-1 text-left font-semibold whitespace-nowrap">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {table.rows.map((r, i) => (
              <tr key={i}>
                {r.map((cell, j) => (
                  <UntrustedText key={j} as="td" className="border-b px-2 py-1 align-top" text={cell} />
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {table.truncated && <p className="text-xs text-muted-foreground">행이 많아 앞쪽만 옮겼습니다.</p>}
    </div>
  );
}

function SlideCard({
  slide,
  lines,
  editable,
  limits,
  onChange,
}: {
  slide: SlideOut;
  lines: string[];
  editable: boolean;
  limits: SlidesView["limits"];
  onChange: (next: string[]) => void;
}) {
  const shown = placeholderShown(slide, lines);
  const origins = new Map(slide.bullets.map((b) => [b.text, b.origin_label]));
  return (
    <li className={cn(card, "space-y-3")} data-testid={`slide-${slide.key}`} aria-label={`슬라이드 ${slide.number}`}>
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="text-xs font-semibold text-muted-foreground">슬라이드 {slide.number}</span>
        <h2 className="min-w-0 break-words text-lg font-bold">{slide.title}</h2>
        {slide.extra && <span className="rounded bg-muted px-2 py-0.5 text-xs">참고 자료 — 보고회 항목 밖</span>}
      </div>
      <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={basisLine(slide)} />
      {shown && (
        <p className="rounded-md border border-dashed p-3 text-sm text-muted-foreground" data-testid="slide-placeholder">
          {shown}
        </p>
      )}
      {editable ? (
        <div className="space-y-2">
          {lines.map((text, i) => (
            <div key={i} className="flex items-start gap-2">
              <div className="min-w-0 flex-1 space-y-1">
                <Textarea
                  aria-label={`슬라이드 ${slide.number} 글머리 ${i + 1}`}
                  value={text}
                  maxLength={limits?.chars}
                  className="min-h-16 text-sm"
                  onChange={(e) => onChange(lines.map((t, j) => (j === i ? e.target.value : t)))}
                />
                <span className="text-xs text-muted-foreground">{origins.get(text) ?? "직접 고침"}</span>
              </div>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`슬라이드 ${slide.number} 글머리 ${i + 1} 지우기`}
                onClick={() => onChange(lines.filter((_, j) => j !== i))}
              >
                <X aria-hidden="true" />
              </Button>
            </div>
          ))}
          {limits && lines.length < limits.bullets && (
            <Button variant="outline" size="sm" onClick={() => onChange([...lines, ""])}>
              <Plus aria-hidden="true" />
              슬라이드 {slide.number} 글머리 더하기
            </Button>
          )}
        </div>
      ) : (
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {lines.map((t, i) => (
            <UntrustedText key={i} as="li" text={t} />
          ))}
        </ul>
      )}
      {slide.table && <SlideTable table={slide.table} />}
    </li>
  );
}

export default function SlidesDoc() {
  const { docId = "" } = useParams();
  const query = useSlides(docId);
  const save = useSaveSlides(docId);
  const view = query.data?.slides;
  const [drafts, setDrafts] = React.useState<Drafts>({});
  const [savedNote, setSavedNote] = React.useState("");
  const [downloadError, setDownloadError] = React.useState<unknown>(null);
  const [downloading, setDownloading] = React.useState(false);
  const loaded = React.useRef<string>("");
  useCrumbTitle(view ? `${view.meeting_label} 발표자료` : null);

  React.useEffect(() => {
    if (!view) return;
    const stamp = `${view.doc_id}:${view.version}`;
    if (loaded.current === stamp) return;
    loaded.current = stamp;
    setDrafts(draftsOf(view));
  }, [view]);

  if (query.error) return <ProblemBanner error={query.error} onRetry={() => void query.refetch()} />;
  if (!view) return <p className="text-sm text-muted-foreground">불러오는 중…</p>;
  const dirty = isDirty(view, drafts);

  const onSave = () => {
    setSavedNote("");
    save.mutate(
      { baseVersion: view.version, slides: changedSlides(view, drafts) },
      { onSuccess: (out) => setSavedNote(out.saved ? "저장했습니다" : "바뀐 것이 없습니다") },
    );
  };
  const onDownload = async () => {
    setDownloadError(null);
    setDownloading(true);
    try {
      const { blob, filename } = await downloadPptx(view.doc_id);
      downloadBlob(blob, filename);
      askRating({ source: "doc", id: view.doc_id });
    } catch (e) {
      setDownloadError(e);
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="space-y-4">
      <BackLink projectId={view.project_id} />
      <section className={cn(card, "space-y-2")} aria-labelledby="slides-title">
        <Eyebrow>SLIDES</Eyebrow>
        <h1 id="slides-title" className="text-2xl font-bold tracking-tight">
          {view.meeting_label} 발표자료
        </h1>
        <UntrustedText as="p" className="break-words font-medium" text={view.cover.title} />
        <p className="inline-block rounded-md bg-apricot px-2 py-1 text-sm font-semibold text-apricot-foreground" data-testid="draft-notice">
          {view.notice}
        </p>
        <p className="text-sm text-muted-foreground" data-testid="order-note">
          {view.basis_note} · {view.order_note}
        </p>
        <ul className="text-sm text-muted-foreground" data-testid="presenter-blank">
          {view.presenter.map((p) => (
            <li key={p.label}>
              {p.label}: <span className="italic">빈칸 — 내려받은 파일에서 직접 적습니다</span>
            </li>
          ))}
        </ul>
        {view.sources.length > 0 && (
          <p className="break-words text-xs text-muted-foreground">
            읽은 문서: {view.sources.map((s) => s.label).join(" · ")}
          </p>
        )}
        {view.dropped_notice && (
          <p className="text-xs text-muted-foreground" data-testid="dropped-notice">
            {view.dropped_notice}
          </p>
        )}
        {view.ai?.notice && <p className="text-sm text-muted-foreground">{view.ai.notice}</p>}
      </section>

      <ol className="space-y-3" aria-label="슬라이드 목록">
        <li className={cn(card, "space-y-1")} aria-label="슬라이드 1">
          <span className="text-xs font-semibold text-muted-foreground">슬라이드 1 · 표지</span>
          <UntrustedText as="p" className="break-words font-bold" text={view.cover.title} />
          <p className="text-sm">{view.cover.subtitle}</p>
        </li>
        {view.slides.map((s) => (
          <SlideCard
            key={s.key}
            slide={s}
            lines={drafts[s.key] ?? []}
            editable={view.editable}
            limits={view.limits}
            onChange={(next) => {
              setSavedNote("");
              setDrafts((d) => ({ ...d, [s.key]: next }));
            }}
          />
        ))}
      </ol>

      <section className={cn(card, "space-y-2")} aria-label="저장·내려받기">
        <div className="flex flex-wrap gap-2">
          {view.editable && (
            <Button type="button" onClick={onSave} disabled={!dirty || save.isPending}>
              <Save aria-hidden="true" />
              {save.isPending ? "저장 중…" : "저장"}
            </Button>
          )}
          <Button type="button" variant="outline" onClick={() => void onDownload()} disabled={dirty || downloading}>
            <Download aria-hidden="true" />
            {downloading ? "만드는 중…" : "PPTX 내려받기"}
          </Button>
          {view.editable && !dirty && !save.isPending && <EditorLink docRef={view.doc_id} />}
        </div>
        {dirty && <p className="text-xs text-muted-foreground">저장하지 않은 고침이 있습니다 — 저장한 뒤 내려받을 수 있습니다.</p>}
        {savedNote && (
          <p className="text-sm" role="status" data-testid="save-note">
            {savedNote}
          </p>
        )}
        <ProblemBanner error={save.error} />
        <ProblemBanner error={downloadError} />
      </section>
    </div>
  );
}
