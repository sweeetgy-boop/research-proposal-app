"""현황 사진 저장본 → HWPX 칸에 넣을 파생 그림 (ADR 0086, 계약 site-photos.md 8.2절 4).

저장본은 이 앱이 격리 자식에서 다시 인코딩한 JPG·PNG 다(촬영 정보 없음, 긴 변 2,000px). 그래서 부모
프로세스의 Pillow 로 다룬다(그림 `adapters/figures/png.py` 와 같은 수준). 하는 일:

1. 칸 비율 상자로 자른다 — `domain/rules/photos.crop_box`(화면의 `object-fit: cover` +
   `object-position` 과 같은 범위).
2. 칸 크기 × dpi 픽셀로 줄인다. 저장본(잘라 낸 상자)보다 키우지 않는다.
3. JPG(품질 88)로 새로 인코딩한다. 메타데이터는 넣지 않는다.
"""

from __future__ import annotations

import io

from rra.domain.rules.photos import crop_box

HWPUNIT_PER_INCH = 7200
JPEG_QUALITY = 88
MAX_SOURCE_PIXELS = 20_000 * 20_000  # 저장본 안전 상한 (실제 저장본은 긴 변 2,000px)


class PhotoUnreadable(ValueError):
    """저장본을 읽을 수 없다 (JPG·PNG 가 아니거나 깨짐)."""


def target_pixels(width_hu: int, height_hu: int, dpi: int) -> tuple[int, int]:
    """칸 크기(HWPUNIT) × dpi → 픽셀."""
    return (
        max(1, round(width_hu / HWPUNIT_PER_INCH * dpi)),
        max(1, round(height_hu / HWPUNIT_PER_INCH * dpi)),
    )


def derive(
    data: bytes,
    *,
    aspect: float,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
    width_hu: int,
    height_hu: int,
    dpi: int = 200,
) -> tuple[bytes, tuple[int, int, int, int], tuple[int, int]]:
    """(JPG 바이트, 잘라 낸 상자 (left, top, w, h), 결과 픽셀 (w, h))."""
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data), formats=["JPEG", "PNG"]) as img:
            if img.width * img.height > MAX_SOURCE_PIXELS:
                raise PhotoUnreadable("저장본이 너무 큽니다.")
            img.load()
            rgb = _rgb(img)
    except PhotoUnreadable:
        raise
    except Exception as exc:  # noqa: BLE001 — Pillow 의 여러 예외를 한 가지로
        raise PhotoUnreadable("사진 파일을 읽을 수 없습니다.") from exc
    left, top, w, h = crop_box(rgb.width, rgb.height, aspect, focus_x, focus_y)
    cropped = rgb.crop((left, top, left + w, top + h))
    want_w, want_h = target_pixels(width_hu, height_hu, dpi)
    scale = min(1.0, want_w / w, want_h / h)  # 키우지 않는다
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    if size != (w, h):
        cropped = cropped.resize(size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    cropped.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue(), (left, top, w, h), size


def _rgb(img):  # noqa: ANN001, ANN202 — PIL.Image
    from PIL import Image

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        base = Image.new("RGB", rgba.size, (255, 255, 255))
        base.paste(rgba, mask=rgba.getchannel("A"))
        return base
    return img.convert("RGB")
