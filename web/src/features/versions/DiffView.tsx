import { diffChars } from "diff";
import type { DiffOut, DiffRow } from "@/api/types";
import { sectionTitle } from "@/lib/sections";
import { Badge } from "@/components/ui/badge";
import { changeLabel, kindLabel } from "@/features/figures/model";

/** 글자 단위 diff. 삭제·추가 문장을 같은 sentence_id(= 같은 자리)로 짝지어 비교한다. */
export function pairRows(removed: DiffRow[], added: DiffRow[]): { before: DiffRow | null; after: DiffRow | null }[] {
  const out: { before: DiffRow | null; after: DiffRow | null }[] = [];
  const usedAdded = new Set<number>();
  removed.forEach((r) => {
    const j = added.findIndex((a, k) => !usedAdded.has(k) && a.sentence_id === r.sentence_id);
    if (j >= 0 && added[j]) {
      usedAdded.add(j);
      out.push({ before: r, after: added[j]! });
    } else out.push({ before: r, after: null });
  });
  added.forEach((a, k) => {
    if (!usedAdded.has(k)) out.push({ before: null, after: a });
  });
  return out;
}

export function CharDiff({ before, after }: { before: string; after: string }) {
  const parts = diffChars(before, after);
  return (
    <p className="whitespace-pre-wrap text-sm leading-relaxed">
      {parts.map((p, i) =>
        p.added ? (
          <ins key={i} className="diff-ins">
            {p.value}
          </ins>
        ) : p.removed ? (
          <del key={i} className="diff-del">
            {p.value}
          </del>
        ) : (
          <span key={i}>{p.value}</span>
        ),
      )}
    </p>
  );
}

function FiguresChanged({ items }: { items: NonNullable<DiffOut["figures_changed"]> }) {
  return (
    <section aria-labelledby="diff-figures" className="rounded-lg border bg-card p-3">
      <h3 id="diff-figures" className="mb-2 text-base font-semibold">
        그림 변경 <span className="text-xs font-normal text-muted-foreground">{items.length}건</span>
      </h3>
      <ul className="space-y-1 text-sm">
        {items.map((f, i) => (
          <li key={`${f.figure_id}-${i}`} className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium">{(f as { name?: string }).name || kindLabel(f.kind)}</span>
            <span className="text-xs text-muted-foreground">{sectionTitle(f.section)}</span>
            <Badge variant={f.change === "removed" || f.change === "excluded" ? "outline" : f.change === "confirmed" ? "success" : "info"}>{changeLabel(f.change)}</Badge>
          </li>
        ))}
      </ul>
    </section>
  );
}

const PHOTO_CHANGE: Record<string, string> = { added: "추가", removed: "삭제", changed: "변경", moved: "위치 변경" };

/** 현황 사진 변경 줄 (ADR 0086) — 묶음 추가·삭제·변경 */
function PhotosChanged({ items }: { items: NonNullable<DiffOut["photos_changed"]> }) {
  return (
    <section aria-labelledby="diff-photos" className="rounded-lg border bg-card p-3" data-testid="diff-photos">
      <h3 id="diff-photos" className="mb-2 text-base font-semibold">
        사진 변경 <span className="text-xs font-normal text-muted-foreground">{items.length}건</span>
      </h3>
      <ul className="space-y-1 text-sm">
        {items.map((p, i) => (
          <li key={i} className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium">{p.number ? `사진 ${p.number}` : "사진 묶음"}</span>
            {p.caption && <span className="min-w-0 break-words text-xs text-muted-foreground">{p.caption}</span>}
            <Badge variant={p.change === "removed" ? "outline" : "info"}>{p.change_label || PHOTO_CHANGE[p.change ?? ""] || "변경"}</Badge>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function DiffView({ diff }: { diff: DiffOut }) {
  const figures = diff.figures_changed ?? [];
  const photos = diff.photos_changed ?? [];
  if (diff.sections.length === 0 && figures.length === 0 && photos.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        v{diff.from} 와 v{diff.to} 의 본문이 같습니다.
      </p>
    );
  }
  if (diff.sections.length === 0) {
    return (
      <div className="space-y-5">
        <p className="text-sm text-muted-foreground">
          v{diff.from} → v{diff.to}: 본문은 같고 {figures.length && photos.length ? "그림·사진" : figures.length ? "그림" : "사진"}만 바뀌었습니다.
        </p>
        {figures.length > 0 && <FiguresChanged items={figures} />}
        {photos.length > 0 && <PhotosChanged items={photos} />}
      </div>
    );
  }
  return (
    <div className="space-y-5">
      <p className="text-sm text-muted-foreground">
        v{diff.from} → v{diff.to}: 바뀐 섹션 {diff.sections.length}개{figures.length > 0 ? ` · 그림 변경 ${figures.length}건` : ""}
        {photos.length > 0 ? ` · 사진 변경 ${photos.length}건` : ""}.{" "}
        <ins className="diff-ins">추가</ins> · <del className="diff-del">삭제</del>
      </p>
      {figures.length > 0 && <FiguresChanged items={figures} />}
      {photos.length > 0 && <PhotosChanged items={photos} />}
      {diff.sections.map((s) => (
        <section key={s.section} aria-labelledby={`diff-${s.section}`} className="rounded-lg border bg-card p-3">
          <h3 id={`diff-${s.section}`} className="mb-2 flex flex-wrap items-center gap-2 text-base font-semibold">
            {sectionTitle(s.section)}
            <span className="text-xs font-normal text-muted-foreground">
              문장 {s.sentences[0]} → {s.sentences[1]}
            </span>
            {s.choices_changed && <Badge variant="info">선택값 변경</Badge>}
            {s.moved.length > 0 && <Badge variant="secondary">이동 {s.moved.length}</Badge>}
          </h3>
          <ul className="space-y-2">
            {pairRows(s.removed, s.added).map((p, i) => (
              <li key={i} className="rounded-md bg-muted/40 p-2">
                {p.before && p.after ? (
                  <CharDiff before={p.before.text} after={p.after.text} />
                ) : p.before ? (
                  <p className="text-sm">
                    <del className="diff-del whitespace-pre-wrap">{p.before.text}</del>
                  </p>
                ) : (
                  <p className="text-sm">
                    <ins className="diff-ins whitespace-pre-wrap">{p.after?.text}</ins>
                  </p>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
