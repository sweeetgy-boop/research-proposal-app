"""보고서에 든 그림을 다시 담는다 (보안 B, ADR 0135) — 격리 자식 안에서만 돈다.

픽셀만 옮겨 새 파일로 만든다. 촬영 위치·기기·주석·미리보기·색 프로필은 따라오지 않는다. 선 그림은
PNG 로(글자가 뭉개지지 않게), 사진(JPEG)은 JPEG 로 담는다. 벡터 그림(WMF·EMF·SVG)은 옮기지 않는다.
"""

from __future__ import annotations

import io
import time
from typing import Any

from rra.adapters.parsing._source_common import Context, Loader, Lost, View, split_view
from rra.domain.models.source_doc import SourceImage

_OPEN = ("PNG", "JPEG", "BMP", "GIF", "TIFF", "WEBP", "JPEG2000", "PCX", "DIB")
_VECTOR = (b"\xd7\xcd\xc6\x9a", b"\x01\x00\x09\x00", b"<svg", b"<?xml")


class ImageBox:
    """그림 이름 → 다시 담은 그림. 같은 그림은 한 번만 담고 번호도 같다."""

    def __init__(self, load: Loader, ctx: Context, extra: dict[str, Any]):
        from PIL import Image

        self.fetch, self.deadline = load, ctx.image_deadline
        self.max_side = int(extra.get("image_max_side_px") or 2400)
        self.max_pixels = int(extra.get("image_max_pixels") or 60_000_000)
        Image.MAX_IMAGE_PIXELS = self.max_pixels  # PDF 쪽(`source_pdf.image`)도 이것을 본다
        self.max_count = int(extra.get("max_images") or 300)
        self.budget = int(float(extra.get("images_total_mb") or 80) * 1024 * 1024)
        self.png_max = int(float(extra.get("png_max_mb") or 3) * 1024 * 1024)
        self.quality = int(extra.get("jpeg_quality") or 90)
        self.done: dict[str, tuple[str, SourceImage | None, str]] = {}
        self.count = 0

    def __call__(self, name: str) -> tuple[str, SourceImage | None, str]:
        if name not in self.done:
            self.done[name] = self._make(name)
        return self.done[name]

    def _make(self, name: str) -> tuple[str, SourceImage | None, str]:
        if self.count >= self.max_count or self.budget <= 0 or time.monotonic() > self.deadline:
            return "", None, "over_budget"
        try:
            path, view = split_view(name)
            image = self._encode(self._open(self.fetch(path)), view)
        except Lost as exc:
            return "", None, exc.reason
        if len(image.data) > self.budget:
            return "", None, "over_budget"
        self.budget -= len(image.data)
        self.count += 1
        return f"i{self.count:03d}", image, ""

    def _open(self, source: Any) -> Any:
        from PIL import Image

        if not isinstance(source, bytes):
            return source  # PDF — 이미 픽셀이다
        if source.lstrip()[:5].startswith(_VECTOR) or source[40:44] == b" EMF":
            raise Lost("vector_format")
        try:
            image = Image.open(io.BytesIO(source), formats=_OPEN)
            if image.width * image.height > self.max_pixels:
                raise Lost("too_large")
            if image.format == "JPEG":  # 디코딩 때 미리 줄여 메모리를 아낀다
                image.draft(image.mode, (self.max_side, self.max_side))
            image.seek(0)
            image.load()
        except Image.DecompressionBombError:
            raise Lost("too_large") from None
        except (MemoryError, Lost):
            raise
        except Exception:  # noqa: BLE001 — 어떤 깨진 그림이든 그 그림만 잃는다
            raise Lost("damaged") from None
        return image

    def _encode(self, image: Any, view: View) -> SourceImage:
        from PIL import Image, ImageOps

        photo = image.format in ("JPEG", "JPEG2000")
        try:
            image = ImageOps.exif_transpose(image) or image
            image = _shown(image, view)
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, (255, 255, 255))
                image.paste(rgba, mask=rgba.getchannel("A"))
            elif image.mode not in ("RGB", "L"):
                image = image.convert("L" if image.mode == "1" else "RGB")
            if max(image.size) > self.max_side:
                image.thumbnail((self.max_side, self.max_side), Image.Resampling.LANCZOS)
            clean = Image.frombytes(image.mode, image.size, image.tobytes())
        except MemoryError:
            raise
        except Exception:  # noqa: BLE001
            raise Lost("damaged") from None
        body = b"" if photo else _bytes(clean, "PNG")
        if photo or len(body) > self.png_max:
            photo, body = True, _bytes(clean, "JPEG", quality=self.quality)
        return SourceImage(
            media_type="image/jpeg" if photo else "image/png",
            width=clean.width,
            height=clean.height,
            data=body,
        )


def _shown(image: Any, view: View) -> Any:
    """문서에 보이는 모습으로 — 잘라 낸 자리는 새 파일에 남지 않는다."""
    wide, high = image.size
    box = (
        round(view.left * wide),
        round(view.top * high),
        max(round(view.left * wide) + 1, round(view.right * wide)),
        max(round(view.top * high) + 1, round(view.bottom * high)),
    )
    if box != (0, 0, wide, high):
        fmt, info = image.format, image.info
        image = image.crop(box)
        image.format, image.info = fmt, info
    if view.turn:
        fmt = image.format
        image = image.rotate(-view.turn, expand=True)
        image.format = fmt
    return image


def _bytes(image: Any, fmt: str, **options: Any) -> bytes:
    out = io.BytesIO()
    image.save(out, format=fmt, **options)
    return out.getvalue()
