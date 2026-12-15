"""현황 사진 디코딩·다시 인코딩 — 격리 자식 프로세스에서만 돈다 (보안 B, 계약 4절).

`_sandbox.run_parser(fd, "photo_intake", limits)` 가 `python -I` 자식을 띄워 이 모듈의 `extract` 를
부른다. rlimit 을 건 뒤에 Pillow·HEIC 디코더를 import 한다. 부모는 여기의 결과만 받는다.

순서: 픽셀 상한 → 판별한 형식으로만 열기 → 첫 프레임 → 회전 정보 반영 → 색 프로필을 sRGB 로 바꾼 뒤
버림 → RGB 8비트(투명은 흰 바탕) → 긴 변 줄임 → 픽셀에서 새로 인코딩. 새로 만든 파일이라 EXIF(촬영
위치·기기)·XMP·주석·미리보기 그림이 따라오지 않는다. 예외 메시지는 밖으로 나가지 않는다(클래스
이름만).
"""

from __future__ import annotations

import base64
import io
import warnings
from typing import Any

_OPEN_FORMATS = {"jpeg": "JPEG", "png": "PNG", "heic": "HEIF"}


class HeicUnavailable(Exception):
    """HEIC 디코더(pillow-heif)가 없다."""


class TooManyPixels(Exception):
    """픽셀 수가 상한을 넘는다 (압축 폭탄)."""


class UnsupportedFormat(Exception):
    pass


def _open(data: bytes, source: str, max_pixels: int) -> Any:
    from PIL import Image

    if source not in _OPEN_FORMATS:
        raise UnsupportedFormat(source)
    if source == "heic":
        try:
            from pillow_heif import register_heif_opener
        except ImportError:
            raise HeicUnavailable() from None
        register_heif_opener()
    Image.MAX_IMAGE_PIXELS = max_pixels
    warnings.simplefilter("error", Image.DecompressionBombWarning)
    image = Image.open(io.BytesIO(data), formats=[_OPEN_FORMATS[source]])
    if image.width * image.height > max_pixels:
        raise TooManyPixels()
    return image


def _to_srgb(image: Any) -> Any:
    """색 프로필이 있으면 sRGB 로 바꾼다. 실패하면 프로필만 버린다."""
    profile = image.info.get("icc_profile")
    if not profile:
        return image
    try:
        from PIL import ImageCms

        src = ImageCms.ImageCmsProfile(io.BytesIO(profile))
        dst = ImageCms.createProfile("sRGB")
        mode = "RGB" if image.mode not in ("RGB", "RGBA") else image.mode
        return ImageCms.profileToProfile(image.convert(mode), src, dst, outputMode=mode)
    except Exception:
        return image


def _flatten(image: Any) -> Any:
    from PIL import Image

    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return image.convert("RGB")


def _encode(image: Any, fmt: str, quality: int) -> bytes:
    buf = io.BytesIO()
    if fmt == "png":
        image.save(buf, format="PNG", optimize=True)
    else:
        image.save(buf, format="JPEG", quality=quality, optimize=True, progressive=False)
    return buf.getvalue()


def extract(data: bytes, limits: dict[str, Any]) -> dict[str, Any]:
    from PIL import Image, ImageOps

    extra = limits.get("extra") or {}
    source = str(extra.get("source_format") or "")
    max_side = int(extra.get("max_side_px") or 2000)
    max_pixels = int(extra.get("max_pixels") or 60_000_000)
    quality = int(extra.get("jpeg_quality") or 88)
    png_max = int(extra.get("png_max_kb") or 3072) * 1024

    image = _open(data, source, max_pixels)
    if (
        source == "jpeg"
    ):  # DCT 단계에서 미리 줄여 디코딩 메모리·시간을 줄인다 (긴 변 ≥ max_side 유지)
        image.draft("RGB", (max_side, max_side))
    image.seek(0)  # 첫 프레임만
    image.load()
    image = ImageOps.exif_transpose(image) or image
    image = _to_srgb(image)
    image = _flatten(image)
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    # 픽셀만 옮긴 새 그림 — info(EXIF·XMP·ICC·주석)가 따라오지 않는다
    clean = Image.frombytes("RGB", image.size, image.tobytes())
    fmt = "png" if source == "png" else "jpeg"
    body = _encode(clean, fmt, quality)
    if fmt == "png" and len(body) > png_max:
        fmt = "jpeg"
        body = _encode(clean, fmt, quality)
    return {
        "format": fmt,
        "width": clean.width,
        "height": clean.height,
        "b64": base64.b64encode(body).decode("ascii"),
    }
