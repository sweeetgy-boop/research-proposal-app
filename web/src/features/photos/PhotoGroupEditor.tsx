/** 묶음 편집기 (계약 9.2절) — 유형(나란히·순서)·사진 순서·이름표·자르기·설명·넣을 항목·위치, 그리고 미리보기.
 *  ① ③ 에서는 고친 것이 바로 화면 상태(sessionStorage)에 들어가고, ④ 에서는 대화 상자 안에서 [적용] 한 번에 서버로 간다.
 *  onChange 는 갱신 함수를 받는다 — 여러 장을 차례로 올릴 때 앞 장이 덮이지 않게. */
import * as React from "react";
import { ArrowLeft, ArrowRight, Crop, Trash2 } from "lucide-react";
import type {
  PhotoGroup,
  PhotoGroupKind,
  PhotoLimitsOut,
  PhotoMetaOut,
} from "@/api/types-photos";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { sectionTitle } from "@/lib/sections";
import {
  DEFAULT_SECTION,
  KIND_LABEL,
  MAX_CAPTION,
  MAX_LABEL,
  MAX_NOTE,
  PHOTO_SECTIONS,
  cellAspect,
  mark,
  movePhoto,
  newPhoto,
  removePhoto,
  slotsLeft,
  switchBlocked,
  switchKind,
  updatePhoto,
} from "./model";
import { PhotoUploader } from "./PhotoUploader";
import { PhotoCropDialog } from "./PhotoCropDialog";
import { PhotoGroupView, viewFromLocal } from "./PhotoGroupView";

export type GroupUpdater = (fn: (g: PhotoGroup) => PhotoGroup) => void;

export interface PhotoEditorLimits {
  accept: string;
  maxMb: number;
  maxTotal: number;
  sections: { key: string; title: string }[];
  defaultSection: string;
}

export function editorLimits(
  config: PhotoLimitsOut | undefined,
): PhotoEditorLimits {
  return {
    accept: config?.accept ?? "image/jpeg,image/png,image/heic,image/heif",
    maxMb: config?.max_upload_mb ?? 10,
    maxTotal: config?.max_total ?? 8,
    sections: config?.sections?.length
      ? config.sections
      : PHOTO_SECTIONS.map((key) => ({ key, title: sectionTitle(key) })),
    defaultSection: config?.default_section ?? DEFAULT_SECTION,
  };
}

export function PhotoGroupEditor({
  group,
  number,
  others,
  limits,
  onChange,
  imageUrl,
  missing,
  onRemovedPhoto,
  position = "idea",
  captionError,
  captionRef,
  touch,
}: {
  group: PhotoGroup;
  /** 지금 묶음의 "사진 n" (모르면 null) */
  number: number | null;
  /** 이 묶음을 뺀 나머지 묶음 — 제안서 전체 8장 상한 */
  others: { photos: unknown[] }[];
  limits: PhotoEditorLimits;
  onChange: GroupUpdater;
  imageUrl: (photoId: string) => string | null;
  missing?: ReadonlySet<string>;
  /** 묶음에서 뺀 사진 (보관함 사진이면 지워도 된다) */
  onRemovedPhoto?: (photoId: string) => void;
  /** idea: 항목 맨 앞·끝을 고른다(① ③ — 아직 문단이 없다). run: 위치는 본문 옆 [위로]·[아래로] 로 */
  position?: "idea" | "run";
  captionError?: string | null;
  captionRef?: React.Ref<HTMLInputElement>;
  touch?: boolean;
}) {
  const uid = React.useId();
  const [cropIndex, setCropIndex] = React.useState<number | null>(null);
  const slots = slotsLeft(group, others, limits.maxTotal);
  const aspect = cellAspect(group.photos);
  const name = number ? `사진 ${number}` : "새 사진 묶음";
  const view = viewFromLocal(group, number, imageUrl, missing);
  const cropPhoto = cropIndex !== null ? group.photos[cropIndex] : undefined;

  const setKind = (kind: PhotoGroupKind) => {
    if (switchBlocked(group, kind)) return;
    onChange((g) => (switchBlocked(g, kind) ? g : switchKind(g, kind)));
  };
  const addUploaded = (meta: PhotoMetaOut) =>
    onChange((g) => ({ ...g, photos: [...g.photos, newPhoto(meta)] }));
  const sectionValue = group.section ?? "";

  return (
    <div
      className="space-y-4"
      data-testid="photo-group-editor"
      data-group={group.id}
    >
      <div
        role="radiogroup"
        aria-label={`${name} 유형`}
        className="flex flex-wrap gap-2"
      >
        {(["side", "sequence"] as const).map((k) => {
          const on = group.kind === k;
          const blocked = switchBlocked(group, k);
          return (
            <label
              key={k}
              className={cn(
                "inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-md border px-4 text-sm font-medium has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring",
                on
                  ? "border-primary bg-primary text-primary-foreground"
                  : "hover:bg-accent",
                blocked && !on && "cursor-not-allowed opacity-50",
              )}
            >
              <input
                type="radio"
                name={`${uid}-kind`}
                value={k}
                checked={on}
                disabled={!!blocked && !on}
                onChange={() => setKind(k)}
                className="sr-only"
              />
              {KIND_LABEL[k]}
              <span className="text-xs font-normal opacity-80">
                {k === "side" ? "(가)(나) · 4장까지" : "①→② · 6장까지"}
              </span>
            </label>
          );
        })}
      </div>
      {group.kind === "sequence" && switchBlocked(group, "side") && (
        <p className="text-xs text-muted-foreground">
          {switchBlocked(group, "side")}
        </p>
      )}

      {group.photos.length > 0 && (
        <ol
          className="grid grid-cols-2 gap-3 sm:grid-cols-3"
          aria-label={`${name}의 사진`}
        >
          {group.photos.map((p, i) => {
            const head = mark(group.kind, i);
            const url = imageUrl(p.id);
            const gone = missing?.has(p.id);
            return (
              <li
                key={p.id}
                className="min-w-0 space-y-1.5 rounded-lg border bg-card p-2"
                data-testid="photo-item"
              >
                <div className="flex items-center justify-between gap-1">
                  <span
                    className="text-sm font-semibold"
                    data-testid="photo-mark"
                  >
                    {head}
                  </span>
                  {gone && (
                    <span className="text-xs text-destructive">
                      지워진 사진
                    </span>
                  )}
                </div>
                <div
                  className="relative overflow-hidden rounded-sm bg-muted"
                  style={{ aspectRatio: String(aspect) }}
                >
                  {url && !gone ? (
                    <img
                      src={url}
                      alt={`${head} 미리보기`}
                      className="absolute inset-0 size-full object-cover"
                      style={{
                        objectPosition: `${p.focus_x * 100}% ${p.focus_y * 100}%`,
                      }}
                      draggable={false}
                    />
                  ) : (
                    <span className="absolute inset-0 flex items-center justify-center p-1 text-center text-[11px] text-muted-foreground">
                      지워진 사진입니다. 다시 올려 주세요.
                    </span>
                  )}
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`${uid}-label-${p.id}`} className="text-xs">
                    {group.kind === "side" ? "이름" : "단계 이름"}{" "}
                    <span className="text-muted-foreground">
                      ({MAX_LABEL}자)
                    </span>
                  </Label>
                  <Input
                    id={`${uid}-label-${p.id}`}
                    value={p.label}
                    maxLength={MAX_LABEL}
                    onChange={(e) =>
                      onChange((g) =>
                        updatePhoto(g, i, { label: e.target.value }),
                      )
                    }
                    placeholder={
                      group.kind === "side" ? "예: 현재" : "예: 점검"
                    }
                  />
                  {group.kind === "sequence" && (
                    <>
                      <Label
                        htmlFor={`${uid}-note-${p.id}`}
                        className="text-xs"
                      >
                        덧붙임{" "}
                        <span className="text-muted-foreground">
                          ({MAX_NOTE}자)
                        </span>
                      </Label>
                      <Input
                        id={`${uid}-note-${p.id}`}
                        value={p.note}
                        maxLength={MAX_NOTE}
                        onChange={(e) =>
                          onChange((g) =>
                            updatePhoto(g, i, { note: e.target.value }),
                          )
                        }
                        placeholder="예: 2명, 30분"
                      />
                    </>
                  )}
                </div>
                <div className="flex flex-wrap gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-11"
                    disabled={i === 0}
                    onClick={() => onChange((g) => movePhoto(g, i, -1))}
                    aria-label={`${head} 앞으로`}
                  >
                    <ArrowLeft aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-11"
                    disabled={i === group.photos.length - 1}
                    onClick={() => onChange((g) => movePhoto(g, i, 1))}
                    aria-label={`${head} 뒤로`}
                  >
                    <ArrowRight aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-11"
                    disabled={!url || gone}
                    onClick={() => setCropIndex(i)}
                    aria-label={`${head} 자르기 위치`}
                  >
                    <Crop aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-11"
                    onClick={() => {
                      onChange((g) =>
                        removePhoto(
                          g,
                          g.photos.findIndex((x) => x.id === p.id),
                        ),
                      );
                      onRemovedPhoto?.(p.id);
                    }}
                    aria-label={`${head} 빼기`}
                  >
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
              </li>
            );
          })}
        </ol>
      )}

      <PhotoUploader
        accept={limits.accept}
        maxMb={limits.maxMb}
        slots={slots}
        onUploaded={addUploaded}
        touch={touch}
        label={name}
      />

      <div className="space-y-1.5">
        <Label htmlFor={`${uid}-caption`}>
          묶음 설명{" "}
          <span className="text-xs text-muted-foreground">
            ({MAX_CAPTION}자, 제안서를 만들 때 필수)
          </span>
        </Label>
        <div className="flex items-center gap-2">
          <span
            className="shrink-0 text-sm text-muted-foreground"
            aria-hidden="true"
          >
            {number ? `사진 ${number}.` : "사진 n."}
          </span>
          <Input
            ref={captionRef}
            id={`${uid}-caption`}
            value={group.caption}
            maxLength={MAX_CAPTION}
            onChange={(e) =>
              onChange((g) => ({
                ...g,
                caption: e.target.value.replace(/[\r\n]+/g, " "),
              }))
            }
            placeholder="예: 우천 시 배수로 막힘 현황"
            aria-invalid={!!captionError}
            aria-describedby={captionError ? `${uid}-caption-err` : undefined}
          />
        </div>
        {captionError && (
          <p
            id={`${uid}-caption-err`}
            className="text-sm text-destructive"
            role="alert"
          >
            {captionError}
          </p>
        )}
        <p className="text-xs text-muted-foreground">
          설명 글만 AI 에게 갑니다. 사진 파일은 어디에도 보내지 않습니다.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor={`${uid}-section`}>넣을 항목</Label>
          <Select
            id={`${uid}-section`}
            className="min-h-11"
            value={sectionValue}
            onChange={(e) =>
              onChange((g) => ({
                ...g,
                section: e.target.value || null,
                after: null,
              }))
            }
          >
            <option value="">
              앱이 정함 — 기본:{" "}
              {limits.sections.find((s) => s.key === limits.defaultSection)
                ?.title ?? sectionTitle(limits.defaultSection)}
            </option>
            {limits.sections.map((s) => (
              <option key={s.key} value={s.key}>
                {s.title}
              </option>
            ))}
          </Select>
        </div>
        {position === "idea" && (
          <fieldset className="space-y-1.5">
            <legend className="text-sm font-medium">항목 안 위치</legend>
            <div className="flex flex-wrap gap-2">
              {[
                { v: null, label: "항목 끝 (문단 뒤)" },
                { v: 0, label: "항목 맨 앞 (문단 앞)" },
              ].map((o) => {
                const on = (group.after === null ? null : 0) === o.v;
                return (
                  <label
                    key={String(o.v)}
                    className={cn(
                      "inline-flex min-h-11 cursor-pointer items-center gap-1.5 rounded-md border px-3 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring",
                      on ? "border-primary bg-primary-soft" : "hover:bg-accent",
                    )}
                  >
                    <input
                      type="radio"
                      name={`${uid}-after`}
                      checked={on}
                      onChange={() => onChange((g) => ({ ...g, after: o.v }))}
                      className="sr-only"
                    />
                    {o.label}
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}
      </div>

      {view && (
        <div
          className="rounded-lg border bg-background p-3"
          data-testid="photo-preview"
        >
          <p className="mb-1 text-xs font-medium text-muted-foreground">
            미리보기 — 제안서에 들어갈 배치
          </p>
          <PhotoGroupView view={view} compact />
        </div>
      )}

      <PhotoCropDialog
        open={cropPhoto !== undefined}
        url={cropPhoto ? imageUrl(cropPhoto.id) : null}
        width={cropPhoto?.width ?? 0}
        height={cropPhoto?.height ?? 0}
        aspect={aspect}
        focusX={cropPhoto?.focus_x ?? 0.5}
        focusY={cropPhoto?.focus_y ?? 0.5}
        title={
          cropIndex !== null
            ? `${mark(group.kind, cropIndex)} 자르기 위치`
            : "자르기 위치"
        }
        onClose={() => setCropIndex(null)}
        onApply={(fx, fy) => {
          const id = cropPhoto?.id;
          setCropIndex(null);
          if (id)
            onChange((g) => ({
              ...g,
              photos: g.photos.map((x) =>
                x.id === id ? { ...x, focus_x: fx, focus_y: fy } : x,
              ),
            }));
        }}
      />
    </div>
  );
}
