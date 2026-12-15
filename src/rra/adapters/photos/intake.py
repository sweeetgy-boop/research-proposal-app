"""PhotoIntakePort 구현 — 격리 자식(`_intake_worker`)이 다시 인코딩한 결과를 부모가 다시 확인한다.

자식 실패는 거절 코드로만 바꾼다(메시지·경로 없음): HEIC 디코더 없음 → photo_heic_unavailable,
그 밖의 모든 실패(깨진 파일·픽셀 상한·시간·메모리) → photo_unreadable.
부모의 재확인: 앞머리가 JPG·PNG 인가, 긴 변이 상한 이하인가, 바이트 수가 상한 안인가.
"""

from __future__ import annotations

import base64
import binascii
import importlib.util

from rra.adapters.sources._sandbox import ParseRejected, SandboxError, SandboxLimits, run_parser
from rra.application.ports.photos import PhotoRejected, ProcessedPhoto
from rra.domain.rules.photo_intake import SNIFF_BYTES, PhotoSettings, sniff

_STORED_MAX_BYTES = 16 * 1024 * 1024  # 저장본 한 장의 안전 상한 (2,000px JPG 는 대개 1MB 안)


def heic_available() -> bool:
    """HEIC 디코더가 설치돼 있는가 — import 하지 않고 찾기만 한다(디코더는 자식에서만 연다)."""
    return importlib.util.find_spec("pillow_heif") is not None


class SandboxPhotoIntake:
    def __init__(self, settings: PhotoSettings, *, heic: bool | None = None):
        self.settings = settings
        self.heic = heic_available() if heic is None else heic

    def limits(self, source_format: str) -> SandboxLimits:
        s = self.settings
        return SandboxLimits(
            timeout_sec=s.decode_timeout_sec,
            mem_mb=s.decode_mem_mb,
            max_input_mb=s.max_upload_mb + 0.01,
            max_output_mb=_STORED_MAX_BYTES * 1.4 / (1024 * 1024),  # base64 부풀림
            extra={
                "source_format": source_format,
                "max_side_px": s.max_side_px,
                "max_pixels": s.max_pixels,
                "jpeg_quality": s.jpeg_quality,
                "png_max_kb": s.png_max_kb,
            },
        )

    async def process(self, fd: int, source_format: str) -> ProcessedPhoto:
        if source_format not in self.settings.formats:
            raise PhotoRejected("photo_type")
        if source_format == "heic" and not self.heic:
            raise PhotoRejected("photo_heic_unavailable")
        try:
            out = await run_parser(fd, "photo_intake", self.limits(source_format))
        except ParseRejected as exc:
            if exc.error == "HeicUnavailable":
                raise PhotoRejected("photo_heic_unavailable") from None
            raise PhotoRejected("photo_unreadable") from None
        except SandboxError:
            raise PhotoRejected("photo_unreadable") from None
        return self.verify(out, source_format)

    def verify(self, out: dict, source_format: str) -> ProcessedPhoto:
        """자식이 준 결과를 믿지 않고 다시 본다. 어긋나면 저장하지 않는다."""
        try:
            data = base64.b64decode(str(out.get("b64") or ""), validate=True)
            width, height = int(out.get("width") or 0), int(out.get("height") or 0)
        except (binascii.Error, ValueError, TypeError):
            raise PhotoRejected("photo_unreadable") from None
        fmt = sniff(data[:SNIFF_BYTES])
        if (
            fmt not in ("jpeg", "png")
            or fmt != out.get("format")
            or not 0 < width <= self.settings.max_side_px
            or not 0 < height <= self.settings.max_side_px
            or not 0 < len(data) <= _STORED_MAX_BYTES
        ):
            raise PhotoRejected("photo_unreadable")
        return ProcessedPhoto(
            data=data, format=fmt, width=width, height=height, source_format=source_format
        )
