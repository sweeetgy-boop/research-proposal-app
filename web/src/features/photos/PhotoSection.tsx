/** ①·③ 의 "현황 사진 (선택)" 접힌 칸 (계약 9.1절). 기본은 접혀 있고 사진이 하나라도 있으면 펼친다.
 *  사진 없이 [다음] 은 지금과 같다. 설정(GET /v1/photos/config)은 펼칠 때 처음 묻는다 — 접힌 채로는 요청이 없다.
 *  설정이 꺼졌거나(enabled false) 받지 못하면 안내 한 줄만 보이고 올리기 도구는 그리지 않는다. */
import * as React from "react";
import { Camera, ImagePlus, ShieldAlert, Trash2 } from "lucide-react";
import type { PhotoGroup } from "@/api/types-photos";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { stagedImageUrl, usePhotoConfig } from "./api";
import {
  MAX_PHOTOS_TOTAL,
  captionMissingMessage,
  emptyGroup,
  numbering,
  totalPhotos,
} from "./model";
import { PhotoGroupEditor, editorLimits } from "./PhotoGroupEditor";
import { forgetStaged, setPhotos, usePhotoStaging } from "./usePhotoStaging";

export const PRIVACY_NOTICE =
  "얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요.";

/** 설명이 빈 묶음을 알릴 때 — 그 묶음으로 초점을 옮기고 문구를 보인다 */
export interface PhotoFocus {
  groupId: string;
  message: string;
}

export function PhotoSection({
  focus,
  touch,
}: {
  focus?: PhotoFocus | null;
  touch?: boolean;
}) {
  const { groups, missing, updateGroup } = usePhotoStaging();
  const [open, setOpen] = React.useState(groups.length > 0);
  const config = usePhotoConfig(open || groups.length > 0);
  const captionRefs = React.useRef(new Map<string, HTMLInputElement>());
  const limits = editorLimits(config.data);
  const total = totalPhotos(groups);
  const maxTotal = config.data?.max_total ?? MAX_PHOTOS_TOTAL;
  const numbers = numbering(groups.filter((g) => g.photos.length > 0)); // 사진이 없는 새 묶음은 번호가 없다

  React.useEffect(() => {
    if (!focus) return;
    setOpen(true);
    // 펼친 뒤 그 묶음의 설명 칸으로
    const t = window.setTimeout(
      () => captionRefs.current.get(focus.groupId)?.focus(),
      0,
    );
    return () => window.clearTimeout(t);
  }, [focus]);

  const c = config.data;
  const lostCount = groups.reduce(
    (s, g) => s + g.photos.filter((p) => missing.has(p.id)).length,
    0,
  );

  const addGroup = () => setPhotos((gs) => [...gs, emptyGroup()]);
  const removeGroup = (g: PhotoGroup) => {
    for (const p of g.photos) forgetStaged(p.id);
    setPhotos((gs) => gs.filter((x) => x.id !== g.id));
  };

  return (
    <details
      className="rounded-lg border bg-card p-4"
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      data-testid="photo-section"
    >
      <summary className="flex min-h-11 cursor-pointer items-center gap-2 font-semibold">
        <Camera className="size-4" aria-hidden="true" />
        현황 사진 (선택)
        {total > 0 && (
          <span className="text-sm font-normal text-muted-foreground">
            {groups.length}묶음 · {total}/{maxTotal}장
          </span>
        )}
      </summary>
      {!c ? (
        <p className="mt-3 text-sm text-muted-foreground" role="status">
          {config.isError
            ? "사진 기능을 불러오지 못했습니다. 사진 없이 그대로 진행할 수 있습니다."
            : open
              ? "불러오는 중…"
              : ""}
        </p>
      ) : !c.enabled ? (
        <p className="mt-3 text-sm text-muted-foreground" role="status">
          지금은 사진 기능이 꺼져 있습니다. 사진 없이 그대로 진행할 수 있습니다.
        </p>
      ) : (
        <div className="mt-4 space-y-4">
          <Alert variant="warning" role="note" data-testid="photo-privacy">
            <ShieldAlert aria-hidden="true" />
            <AlertDescription>
              <p className="font-semibold">
                {c.privacy_notice || PRIVACY_NOTICE}
              </p>
              <p className="mt-1 text-xs">
                {c.formats.join("·")}, 한 장 {c.max_upload_mb}MB 까지 · 제안서
                전체 {maxTotal}장 · 올린 사진은{" "}
                {Math.round(c.staging_hours / 24) || 1}일 안에 제안서를 만들지
                않으면 지워집니다.
              </p>
            </AlertDescription>
          </Alert>
          <p className="text-sm text-muted-foreground">
            사진은 묶음 단위로 제안서에 "사진 n" 으로 들어갑니다.
            나란히(비교)·순서(작업 흐름) 중에 고르고, 묶음마다 설명을 한 줄
            적으십시오. 사진 없이도 그대로 진행할 수 있습니다.
          </p>
          {lostCount > 0 && (
            <Alert variant="destructive" role="alert">
              <AlertDescription>
                지워진 사진이 {lostCount}장 있습니다 — 보관 기간이 지났습니다.
                그 사진을 빼고 다시 올려 주세요.
              </AlertDescription>
            </Alert>
          )}

          {groups.map((g) => {
            const n = numbers[g.id] ?? null;
            const err = focus?.groupId === g.id ? focus.message : null;
            return (
              <section
                key={g.id}
                className="space-y-3 rounded-lg border p-3"
                aria-label={n ? `사진 ${n} 묶음` : "사진 묶음"}
                data-testid="photo-group"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-base font-semibold">
                    {n ? `사진 ${n}` : "사진 묶음"}
                  </h3>
                  <Button
                    type="button"
                    variant="ghost"
                    className="min-h-11"
                    onClick={() => removeGroup(g)}
                    aria-label={`${n ? `사진 ${n}` : "이"} 묶음 삭제`}
                  >
                    <Trash2 aria-hidden="true" />
                    묶음 삭제
                  </Button>
                </div>
                <PhotoGroupEditor
                  group={g}
                  number={n}
                  others={groups.filter((x) => x.id !== g.id)}
                  limits={limits}
                  onChange={(fn) => updateGroup(g.id, fn)}
                  imageUrl={stagedImageUrl}
                  missing={missing}
                  onRemovedPhoto={forgetStaged}
                  captionError={err}
                  captionRef={(el) => {
                    if (el) captionRefs.current.set(g.id, el);
                    else captionRefs.current.delete(g.id);
                  }}
                  touch={touch}
                />
              </section>
            );
          })}

          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={addGroup}
            disabled={total >= maxTotal}
            data-testid="photo-add-group"
          >
            <ImagePlus aria-hidden="true" />
            사진 묶음 추가
          </Button>
          {total >= maxTotal && (
            <p className="text-xs text-muted-foreground">
              사진은 제안서 전체에서 {maxTotal}장까지입니다.
            </p>
          )}
        </div>
      )}
    </details>
  );
}

/** [초안 생성] 전에 — 지워진 사진이 든 묶음, 설명이 빈 묶음(번호가 가장 작은 것). 없으면 null.
 *  사진이 아직 없는 새 묶음은 요청에 실리지 않으므로 막지 않는다 */
export function photoGateProblem(
  groups: PhotoGroup[],
  missing: ReadonlySet<string> = new Set(),
): PhotoFocus | null {
  const sent = groups.filter((g) => g.photos.length > 0);
  const numbers = numbering(sent);
  const ordered = [...sent].sort(
    (a, b) => (numbers[a.id] ?? 0) - (numbers[b.id] ?? 0),
  );
  const lost = ordered.find((g) => g.photos.some((p) => missing.has(p.id)));
  if (lost)
    return {
      groupId: lost.id,
      message: `지워진 사진이 있습니다 — 빼고 다시 올려 주세요 (사진 ${numbers[lost.id]}).`,
    };
  const blank = ordered.find((g) => !g.caption.trim());
  if (blank)
    return {
      groupId: blank.id,
      message: captionMissingMessage(numbers[blank.id]!),
    };
  return null;
}
