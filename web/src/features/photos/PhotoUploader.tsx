/** 사진 올리기 (계약 9.2절) — 터치 기기는 [사진 찍기]·[앨범에서 고르기], PC 는 끌어다 놓기 + [파일 선택].
 *  한 장씩 차례로 POST /v1/photos (몸통 = 파일 그대로). 올리기 전에 크기·남은 자리를 보고, 장마다 진행·실패 사유를 보인다.
 *  형식은 서버가 내용으로 판별한다(이름·확장자는 믿지 않는다). */
import * as React from "react";
import {
  Camera,
  CheckCircle2,
  ImagePlus,
  Loader2,
  Upload,
  XCircle,
} from "lucide-react";
import type { PhotoMetaOut } from "@/api/types-photos";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { uploadPhoto } from "./api";
import { fileRefusal, photoErrorMessage } from "./model";

type ItemState = "waiting" | "uploading" | "done" | "failed";
interface Item {
  key: number;
  name: string;
  state: ItemState;
  message?: string;
}

const DEFAULT_ACCEPT = "image/jpeg,image/png,image/heic,image/heif";

/** 터치가 주된 입력인 기기(스마트폰·태블릿) */
export function isTouchDevice(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(pointer: coarse)").matches
  );
}

export function PhotoUploader({
  accept = DEFAULT_ACCEPT,
  maxMb = 10,
  slots,
  onUploaded,
  disabled,
  touch,
  label = "사진",
}: {
  accept?: string;
  maxMb?: number;
  /** 더 넣을 수 있는 장수 (묶음 상한·전체 8장) */
  slots: number;
  onUploaded: (meta: PhotoMetaOut) => void;
  disabled?: boolean;
  /** 시험용 — 터치 기기 여부를 정한다(기본: pointer: coarse) */
  touch?: boolean;
  /** 접근 이름 앞말 ("사진 1 묶음") */
  label?: string;
}) {
  const [items, setItems] = React.useState<Item[]>([]);
  const [over, setOver] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const cameraRef = React.useRef<HTMLInputElement>(null);
  const seq = React.useRef(0);
  const coarse = touch ?? isTouchDevice();
  const off = disabled || busy || slots <= 0;

  const patch = (key: number, p: Partial<Item>) =>
    setItems((xs) => xs.map((x) => (x.key === key ? { ...x, ...p } : x)));

  const run = async (files: File[]) => {
    if (files.length === 0) return;
    const fresh: Item[] = files.map((f) => ({
      key: ++seq.current,
      name: f.name || "사진",
      state: "waiting",
    }));
    setItems(fresh);
    setBusy(true);
    let left = slots;
    for (let i = 0; i < files.length; i++) {
      const file = files[i]!;
      const item = fresh[i]!;
      if (left <= 0) {
        patch(item.key, {
          state: "failed",
          message: "더 넣을 자리가 없습니다 (묶음 상한 또는 제안서 전체 8장).",
        });
        continue;
      }
      const refusal = fileRefusal(file, maxMb);
      if (refusal) {
        patch(item.key, { state: "failed", message: refusal });
        continue;
      }
      patch(item.key, { state: "uploading" });
      try {
        const out = await uploadPhoto(file);
        patch(item.key, { state: "done" });
        left -= 1;
        onUploaded(out.photo);
      } catch (e) {
        patch(item.key, { state: "failed", message: photoErrorMessage(e) });
      }
    }
    setBusy(false);
    // 다 올렸으면 성공한 줄은 지운다 — 실패한 줄만 남겨 사유를 보인다
    setItems((xs) => xs.filter((x) => x.state === "failed"));
  };

  const fromInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = ""; // 같은 파일을 다시 고를 수 있게
    void run(files);
  };

  const uploading = items.filter(
    (x) => x.state === "uploading" || x.state === "waiting",
  ).length;
  const done = items.filter((x) => x.state === "done").length;

  return (
    <div className="space-y-2" data-testid="photo-uploader">
      <input
        ref={fileRef}
        type="file"
        accept={accept}
        multiple
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={fromInput}
        data-testid="photo-file-input"
        disabled={off}
      />
      {coarse && (
        <input
          ref={cameraRef}
          type="file"
          accept="image/*"
          capture="environment"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          onChange={fromInput}
          data-testid="photo-camera-input"
          disabled={off}
        />
      )}
      {coarse ? (
        <div className="grid grid-cols-2 gap-2">
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => cameraRef.current?.click()}
            disabled={off}
            aria-label={`${label} — 사진 찍기`}
          >
            <Camera aria-hidden="true" />
            사진 찍기
          </Button>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => fileRef.current?.click()}
            disabled={off}
            aria-label={`${label} — 앨범에서 고르기`}
          >
            <ImagePlus aria-hidden="true" />
            앨범에서 고르기
          </Button>
        </div>
      ) : (
        <div
          className={cn(
            "flex flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-4 text-center text-sm text-muted-foreground transition-colors",
            over && !off && "border-primary bg-primary-soft",
            off && "opacity-60",
          )}
          data-testid="photo-dropzone"
          onDragOver={(e) => {
            if (off) return;
            e.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setOver(false);
            if (off) return;
            void run(Array.from(e.dataTransfer.files ?? []));
          }}
        >
          <Upload className="size-5" aria-hidden="true" />
          <span>사진을 여기에 끌어다 놓거나</span>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => fileRef.current?.click()}
            disabled={off}
            aria-label={`${label} — 파일 선택`}
          >
            파일 선택
          </Button>
        </div>
      )}
      {slots <= 0 && !disabled && (
        <p className="text-xs text-muted-foreground">
          이 묶음에는 더 넣을 수 없습니다 (나란히 4장·순서 6장, 제안서 전체
          8장).
        </p>
      )}
      <div aria-live="polite" className="space-y-1">
        {busy && (
          <p className="flex items-center gap-1.5 text-sm" role="status">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            올리는 중 ({done + 1}/{items.length}) — {uploading}장 남음
          </p>
        )}
        {items.length > 0 && (
          <ul className="space-y-1 text-sm" aria-label="올리기 결과">
            {items.map((x) => (
              <li
                key={x.key}
                className="flex items-start gap-1.5 break-words"
                data-state={x.state}
              >
                {x.state === "failed" ? (
                  <XCircle
                    className="mt-0.5 size-4 shrink-0 text-destructive"
                    aria-hidden="true"
                  />
                ) : x.state === "done" ? (
                  <CheckCircle2
                    className="mt-0.5 size-4 shrink-0 text-success"
                    aria-hidden="true"
                  />
                ) : (
                  <Loader2
                    className={cn(
                      "mt-0.5 size-4 shrink-0",
                      x.state === "uploading" && "animate-spin",
                    )}
                    aria-hidden="true"
                  />
                )}
                <span className="min-w-0 flex-1">
                  <span className="font-medium">{x.name}</span>
                  {x.state === "failed" && (
                    <span className="block text-destructive">{x.message}</span>
                  )}
                  {x.state === "uploading" && (
                    <span className="text-muted-foreground"> — 올리는 중</span>
                  )}
                  {x.state === "waiting" && (
                    <span className="text-muted-foreground"> — 대기</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
