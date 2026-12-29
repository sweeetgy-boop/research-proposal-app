"""SourceReaderPort 구현 — 올린 보고서(HWPX·HWP·PDF·DOCX) → `SourceRead` (ADR 0135).

파일은 격리 자식 프로세스(`adapters/sources/_sandbox.run_parser`)에서만 연다 — 보안 B: 최소 환경,
시간·메모리·출력 상한, zip 상한, defusedxml. 형식별 읽기와 판정 규칙, 그림 다시 담기까지 모두
자식의 일이고(`_source_worker`), 이 프로세스는 결과를 모델로 다시 맞추고 번호가 서로 맞는지만
본다. 동시에 띄우는 자식 수는 `_gate.ParseGate` 가 막는다 — 읽기 객체는 기능에 하나만 만든다.

실패는 `SourceUnreadable(code)` 하나로만 — 메시지에 파일 내용·경로를 넣지 않는다.
"""

from __future__ import annotations

import base64
import os
import tempfile
from dataclasses import replace
from typing import Any

from pydantic import ValidationError

from rra.adapters.parsing._gate import GateBusy, ParseGate
from rra.adapters.sources._sandbox import (
    InputTooLarge,
    OutputTooLarge,
    ParseMemoryExceeded,
    ParseTimeout,
    SandboxError,
    SandboxLimits,
    run_parser,
)
from rra.application.ports.source_reader import SourceUnreadable
from rra.domain.models.source_doc import SourceDoc, SourceImage, SourceRead
from rra.domain.models.source_settings import SourceReaderSettings
from rra.domain.rules import source_structure

PARSER = "source_doc"  # adapters/sources/_worker.PARSERS
_MB = 1024 * 1024
# 확장자 → 형식. 옛 형식은 읽지 않지만 까닭을 가려 말한다
_FORMATS = {"hwpx": "hwpx", "hwp": "hwp", "pdf": "pdf", "docx": "docx", "docm": "docx"}
_OLD = frozenset({"doc", "hwt", "hml"})


def limits_of(cfg: SourceReaderSettings) -> SandboxLimits:
    extra = {
        "max_unpacked_mb": cfg.max_unpacked_mb,
        "max_xml_mb": cfg.max_xml_mb,
        "max_image_mb": cfg.max_image_mb,
        "max_images": cfg.max_images,
        "images_total_mb": cfg.images_total_mb,
        "image_max_side_px": cfg.image_max_side_px,
        "image_max_pixels": cfg.image_max_pixels,
        "png_max_mb": cfg.png_max_mb,
        "jpeg_quality": cfg.jpeg_quality,
        "structure": cfg.structure.model_dump(mode="json"),
    }
    return SandboxLimits(
        timeout_sec=cfg.timeout_sec,
        mem_mb=cfg.memory_mb,
        max_input_mb=cfg.max_file_mb,
        # 그림은 글자(base64)로 나오므로 3분의 4 배, 글과 표는 따로 여유를 둔다
        max_output_mb=cfg.images_total_mb * 4 / 3 + 40,
        max_zip_entries=5000,
        max_pdf_pages=cfg.max_pages,
        max_text_chars=cfg.max_text_chars,
        extra=extra,
    )


class SandboxSourceReader:
    def __init__(self, cfg: SourceReaderSettings | None = None):
        self.cfg = cfg or SourceReaderSettings()
        self.limits = limits_of(self.cfg)
        self._gate = ParseGate(self.cfg.max_parallel, self.cfg.queue_wait_sec)

    def __repr__(self) -> str:
        return f"SandboxSourceReader({self._gate})"

    async def read(self, name: str, data: bytes) -> SourceRead:
        suffix = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        expected = _FORMATS.get(suffix)
        if not data:
            raise SourceUnreadable("empty")
        if expected is None:
            raise SourceUnreadable("old_format" if suffix in _OLD else "unsupported")
        if len(data) > self.cfg.max_file_mb * _MB:
            raise SourceUnreadable("too_large")
        try:  # 차례를 기다린다 — 상한 시간 안에 오지 않으면 `busy`
            async with self._gate.slot():
                out = await self._child(data, expected)
        except GateBusy:
            raise SourceUnreadable("busy") from None
        if "rejected" in out:
            raise SourceUnreadable(str(out["rejected"]), actual=str(out.get("actual") or ""))
        return _checked(out)

    async def _child(self, data: bytes, expected: str) -> dict[str, Any]:
        extra = {**self.limits.extra, "expected": expected}
        limits = replace(self.limits, extra=extra)
        with tempfile.TemporaryFile() as spool:
            spool.write(data)
            spool.flush()
            os.lseek(spool.fileno(), 0, os.SEEK_SET)
            try:
                return await run_parser(spool.fileno(), PARSER, limits)
            except ParseTimeout:
                raise SourceUnreadable("timeout") from None
            except (InputTooLarge, OutputTooLarge, ParseMemoryExceeded):
                raise SourceUnreadable("too_large") from None
            except SandboxError:
                raise SourceUnreadable("unreadable") from None


def _checked(out: dict[str, Any]) -> SourceRead:
    """자식의 결과를 모델로 다시 맞춘다 — 꼴이 다르거나 번호가 맞지 않으면 버린다."""
    try:
        doc = SourceDoc.model_validate(out.get("doc"))
        images = {
            str(number): SourceImage(
                media_type=found["media_type"],
                width=found["width"],
                height=found["height"],
                data=base64.b64decode(found["b64"], validate=True),
            )
            for number, found in (out.get("images") or {}).items()
        }
    except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
        raise SourceUnreadable("unreadable") from None
    if not source_structure.consistent(doc, images):
        raise SourceUnreadable("unreadable")
    return SourceRead(doc=doc, images=images)
