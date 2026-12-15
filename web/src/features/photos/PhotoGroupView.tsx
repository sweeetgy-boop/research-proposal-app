/** 사진 묶음 읽기 전용 미리보기 — HWPX 와 같은 격자 (계약 8.1·9.2절).
 *  가로 칸은 격자의 폭 비율(fr), 사진 칸은 묶음 칸 비율 + object-fit: cover + object-position(자르기 위치),
 *  화살표 칸은 →, 아래 이름표 줄, 맨 아래 "사진 n. 설명". 1장 묶음은 폭 70% 가운데. 화면 폭에 맞춰 같은 비율로 줄어든다
 *  (390px 에서도 3장 한 줄은 3장 한 줄). */
import { ImageOff } from "lucide-react";
import type {
  PhotoGroup,
  PhotoGroupKind,
  PhotoGroupOut,
} from "@/api/types-photos";
import { cn } from "@/lib/utils";
import {
  ARROW,
  captionLine,
  cellAspect,
  labelText,
  layout,
  type CellKind,
  type ColumnKind,
} from "./model";

export interface ViewPhoto {
  id: string;
  url: string | null;
  labelText: string;
  focusX: number;
  focusY: number;
  missing?: boolean;
}

export interface ViewGroup {
  kind: PhotoGroupKind;
  number: number | null;
  caption: string;
  aspect: number;
  blockShare: number;
  columns: [ColumnKind, number][];
  cells: [CellKind, number | null][][];
  photos: ViewPhoto[];
}

/** ① 화면 상태의 묶음 → 미리보기 (서버 없이 같은 규칙으로 계산) */
export function viewFromLocal(
  group: PhotoGroup,
  number: number | null,
  imageUrl: (id: string) => string | null,
  missing?: ReadonlySet<string>,
): ViewGroup | null {
  if (group.photos.length === 0) return null;
  const grid = layout(group.kind, group.photos.length);
  return {
    kind: group.kind,
    number,
    caption: group.caption,
    aspect: cellAspect(group.photos),
    blockShare: grid.blockShare,
    columns: grid.columns,
    cells: grid.cells,
    photos: group.photos.map((p, i) => ({
      id: p.id,
      url: imageUrl(p.id),
      labelText: labelText(group, i),
      focusX: p.focus_x,
      focusY: p.focus_y,
      missing: missing?.has(p.id) ?? false,
    })),
  };
}

/** 서버 응답(RunPhotosOut.groups[]) → 미리보기 — 서버가 준 격자를 그대로 쓴다 */
export function viewFromServer(group: PhotoGroupOut): ViewGroup {
  return {
    kind: group.kind,
    number: group.number,
    caption: group.caption,
    aspect: group.grid.aspect,
    blockShare: group.grid.block_share,
    columns: group.grid.columns,
    cells: group.grid.cells,
    photos: group.photos.map((p) => ({
      id: p.id,
      url: p.url,
      labelText: p.label_text,
      focusX: p.focus_x,
      focusY: p.focus_y,
    })),
  };
}

export function PhotoGroupView({
  view,
  className,
  compact,
}: {
  view: ViewGroup;
  className?: string;
  compact?: boolean;
}) {
  const template = view.columns
    .map(([, share]) => `minmax(0, ${share}fr)`)
    .join(" ");
  const labelled = view.photos.some((p) => p.labelText);
  const n = view.number;
  const name = n ? `사진 ${n}` : "사진 묶음";
  return (
    <figure
      className={cn("my-3 space-y-1.5", className)}
      data-testid="photo-group-view"
      data-kind={view.kind}
      data-count={view.photos.length}
    >
      <div
        className="mx-auto"
        style={{ width: `${view.blockShare * 100}%` }}
        data-testid="photo-grid"
      >
        {view.cells.map((row, r) => (
          <div key={r} className={cn(r > 0 && "mt-1.5")}>
            <div
              className="grid items-center"
              style={{ gridTemplateColumns: template }}
              data-row={r}
            >
              {row.map(([kind, index], c) => {
                if (kind === "photo" && index !== null) {
                  const p = view.photos[index]!;
                  return (
                    <PhotoCell
                      key={c}
                      photo={p}
                      aspect={view.aspect}
                      alt={`${name} — ${p.labelText || `${index + 1}번째 사진`}`}
                    />
                  );
                }
                if (kind === "arrow")
                  return (
                    <span
                      key={c}
                      className="text-center text-base font-semibold text-muted-foreground"
                      aria-hidden="true"
                      data-cell="arrow"
                    >
                      {ARROW}
                    </span>
                  );
                return <span key={c} aria-hidden="true" data-cell={kind} />;
              })}
            </div>
            {labelled && (
              <div
                className="grid"
                style={{ gridTemplateColumns: template }}
                data-label-row={r}
              >
                {row.map(([kind, index], c) => (
                  <span
                    key={c}
                    className={cn(
                      "break-words px-0.5 pt-0.5 text-center leading-snug text-foreground",
                      compact ? "text-[11px]" : "text-xs",
                    )}
                  >
                    {kind === "photo" && index !== null
                      ? view.photos[index]!.labelText
                      : ""}
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
      <figcaption className="break-words text-center text-sm">
        {n ? captionLine(n, view.caption) : view.caption}
        {!view.caption && (
          <span className="text-muted-foreground"> (설명 없음)</span>
        )}
      </figcaption>
    </figure>
  );
}

function PhotoCell({
  photo,
  aspect,
  alt,
}: {
  photo: ViewPhoto;
  aspect: number;
  alt: string;
}) {
  return (
    <div
      className="relative overflow-hidden rounded-sm bg-muted"
      style={{ aspectRatio: String(aspect) }}
      data-cell="photo"
    >
      {photo.missing || !photo.url ? (
        <div
          className="absolute inset-0 flex flex-col items-center justify-center gap-1 p-1 text-center text-[11px] text-muted-foreground"
          role="img"
          aria-label="지워진 사진"
        >
          <ImageOff className="size-4" aria-hidden="true" />
          <span>지워진 사진입니다. 다시 올려 주세요.</span>
        </div>
      ) : (
        <img
          src={photo.url}
          alt={alt}
          loading="lazy"
          draggable={false}
          className="absolute inset-0 size-full object-cover"
          style={{
            objectPosition: `${photo.focusX * 100}% ${photo.focusY * 100}%`,
          }}
        />
      )}
    </div>
  );
}
