/** 자르기 미리보기 (계약 1·9.2절) — 사진 전체를 보이고 묶음 칸 비율의 틀을 겹친다. 틀 밖(잘리는 범위)은 어둡게.
 *  끌어서(포인터·터치) 옮기고 화살표 키로도 옮긴다. 값은 focus_x·focus_y(0~1, CSS object-position 과 같은 뜻).
 *  원본(저장본)은 자르지 않는다 — 화면과 HWPX 가 같은 상자(cropBox)로 보일 범위만 정한다. 작은 화면에서는 대화 상자가 화면 전체. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { cropBox } from "./model";

const STEP = 0.05;

export function PhotoCropDialog({
  open,
  url,
  width,
  height,
  aspect,
  focusX,
  focusY,
  title = "자르기 위치",
  onApply,
  onClose,
}: {
  open: boolean;
  url: string | null;
  /** 저장본 픽셀 (0 이면 그림이 열린 뒤 그림 크기로) */
  width: number;
  height: number;
  /** 묶음 칸 비율 (가로÷세로) */
  aspect: number;
  focusX: number;
  focusY: number;
  title?: string;
  onApply: (focusX: number, focusY: number) => void;
  onClose: () => void;
}) {
  const [fx, setFx] = React.useState(focusX);
  const [fy, setFy] = React.useState(focusY);
  const [natural, setNatural] = React.useState<{ w: number; h: number } | null>(
    null,
  );
  const boxRef = React.useRef<HTMLDivElement>(null);
  const drag = React.useRef<{
    x: number;
    y: number;
    fx: number;
    fy: number;
  } | null>(null);

  React.useEffect(() => {
    if (open) {
      setFx(focusX);
      setFy(focusY);
    }
  }, [open, focusX, focusY]);

  const w = width > 0 ? width : (natural?.w ?? 0);
  const h = height > 0 ? height : (natural?.h ?? 0);
  const known = w > 0 && h > 0;
  const [left, top, cw, ch] = known
    ? cropBox(w, h, aspect, fx, fy)
    : [0, 0, 1, 1];
  const horizontal = known && cw < w;
  const vertical = known && ch < h;
  const noCrop = known && !horizontal && !vertical;

  const clamp = (v: number) =>
    Math.round(Math.min(Math.max(v, 0), 1) * 1000) / 1000;
  const move = (dx: number, dy: number) => {
    if (horizontal) setFx((v) => clamp(v + dx));
    if (vertical) setFy((v) => clamp(v + dy));
  };

  const onPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if (noCrop || !known) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, fx, fy };
  };
  const onPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const d = drag.current;
    const el = boxRef.current;
    if (!d || !el) return;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    // 화면 픽셀 → 저장본 픽셀 → 넘치는 폭 대비 비율
    const dxImg = ((e.clientX - d.x) * w) / rect.width;
    const dyImg = ((e.clientY - d.y) * h) / rect.height;
    if (horizontal && w - cw > 0) setFx(clamp(d.fx + dxImg / (w - cw)));
    if (vertical && h - ch > 0) setFy(clamp(d.fy + dyImg / (h - ch)));
  };
  const onPointerUp = () => {
    drag.current = null;
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const map: Record<string, [number, number]> = {
      ArrowLeft: [-STEP, 0],
      ArrowRight: [STEP, 0],
      ArrowUp: [0, -STEP],
      ArrowDown: [0, STEP],
    };
    const d = map[e.key];
    if (!d) return;
    e.preventDefault();
    move(d[0], d[1]);
  };

  const pct = (v: number, of: number) => `${(v / of) * 100}%`;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      description="밝은 틀 안이 제안서에 보이는 범위입니다. 틀을 끌거나 화살표 키로 옮기십시오. 원본은 그대로 보관됩니다."
      className="max-sm:h-dvh max-sm:w-screen max-sm:max-w-none max-sm:max-h-none max-sm:rounded-none"
      footer={
        <>
          <Button
            type="button"
            variant="ghost"
            className="min-h-11"
            onClick={() => {
              setFx(0.5);
              setFy(0.5);
            }}
          >
            가운데로
          </Button>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={onClose}
          >
            취소
          </Button>
          <Button
            type="button"
            className="min-h-11"
            onClick={() => onApply(fx, fy)}
          >
            적용
          </Button>
        </>
      }
    >
      {url ? (
        <div className="space-y-2">
          <div
            ref={boxRef}
            className="relative mx-auto w-full max-w-md touch-none select-none overflow-hidden rounded-md bg-muted"
            style={known ? { aspectRatio: `${w} / ${h}` } : undefined}
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            data-testid="crop-area"
          >
            <img
              src={url}
              alt="자를 사진 전체"
              draggable={false}
              className="block size-full object-contain"
              onLoad={(e) =>
                setNatural({
                  w: e.currentTarget.naturalWidth,
                  h: e.currentTarget.naturalHeight,
                })
              }
            />
            {known && (
              <div
                className="absolute cursor-move rounded-sm outline-2 outline-white focus-visible:outline-ring"
                style={{
                  left: pct(left, w),
                  top: pct(top, h),
                  width: pct(cw, w),
                  height: pct(ch, h),
                  boxShadow: "0 0 0 9999px rgb(0 0 0 / 0.55)",
                }}
                tabIndex={0}
                role="group"
                aria-label={`보일 범위 — 가로 ${Math.round(fx * 100)}%, 세로 ${Math.round(fy * 100)}% 위치. 화살표 키로 옮깁니다`}
                onKeyDown={onKeyDown}
                data-testid="crop-frame"
                data-fx={fx}
                data-fy={fy}
              />
            )}
          </div>
          {noCrop && (
            <p className="text-sm text-muted-foreground">
              잘리는 곳이 없습니다.
            </p>
          )}
          {!noCrop && known && (
            <p className="text-xs text-muted-foreground">
              {horizontal ? "좌우" : "위아래"}가 잘립니다 — 묶음 안 사진은 같은
              높이로 맞춥니다.
            </p>
          )}
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          사진을 불러오지 못했습니다.
        </p>
      )}
    </Dialog>
  );
}
