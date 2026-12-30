"""보도자료 첨부(HWPX·HWP·PDF)의 글 — 격리 자식 프로세스에서만 연다(보안 B).

파일은 이름 없는 임시 파일로 자식에 넘기고 닫는 순간 사라진다. 읽은 글은 돌려줄 뿐 적지 않는다.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from rra.adapters.sources._sandbox import SandboxError, SandboxLimits, run_parser
from rra.adapters.sources.alio._models import ExtractResult
from rra.adapters.sources.alio.filecheck import FileRejected, check_magic

FORMATS = ("hwpx", "hwp", "pdf")  # 글이 온전한 차례
Runner = Callable[[int, str, SandboxLimits], Awaitable[dict[str, Any]]]
_EXT = re.compile(r"\.([A-Za-z0-9]{2,5})\s*(?:\(|$)")
_SIDE = re.compile(r"참고|별첨|붙임|첨부|사진|포스터|영문")


@dataclass(frozen=True)
class Attached:
    name: str
    url: str

    @property
    def fmt(self) -> str:
        m = _EXT.search(self.name)
        return m[1].lower() if m else ""


def in_order(files: Sequence[Attached]) -> list[Attached]:
    """읽을 차례 — 본문으로 보이는 것 먼저, 그 안에서 HWPX·HWP·PDF."""
    readable = [f for f in files if f.fmt in FORMATS]
    return sorted(readable, key=lambda f: (bool(_SIDE.search(f.name)), FORMATS.index(f.fmt)))


class AttachmentReader:
    def __init__(self, limits: SandboxLimits, *, runner: Runner = run_parser):
        self.limits = limits
        self._runner = runner

    async def text(self, fmt: str, data: bytes) -> str:
        """읽지 못하면 빈 글."""
        if fmt not in FORMATS or not data:
            return ""
        try:
            check_magic(fmt, data[:8])
            with tempfile.TemporaryFile() as spool:
                spool.write(data)
                spool.flush()
                os.lseek(spool.fileno(), 0, os.SEEK_SET)
                out = await self._runner(spool.fileno(), fmt, self.limits)
            return ExtractResult.model_validate(out).text
        except (FileRejected, SandboxError, ValidationError):
            return ""
