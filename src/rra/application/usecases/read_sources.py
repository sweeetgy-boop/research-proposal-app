"""올린 보고서 여러 개 읽기 (ADR 0135) — 하나를 못 읽어도 나머지는 읽는다.

    results = await ReadSources(reader)([SourceFile(name, data), …])
    for r in results:                 # 올린 차례 그대로
        r.read or r.message           # 읽은 결과, 아니면 화면에 보일 까닭

차례로 하나씩 읽는다 — 한 사람이 올린 파일들이 서로 읽을 차례를 다투어 "지금 올리는 파일이
많습니다"가 나오지 않게 한다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from rra.application.ports.source_reader import SourceReaderPort, SourceUnreadable
from rra.domain.models.source_doc import SourceFile, SourceResult

logger = logging.getLogger("rra.sources")


class ReadSources:
    def __init__(self, reader: SourceReaderPort):
        self._reader = reader

    async def __call__(self, files: Sequence[SourceFile]) -> list[SourceResult]:
        return [await self._one(file) for file in files]

    async def _one(self, file: SourceFile) -> SourceResult:
        try:
            return SourceResult(name=file.name, read=await self._reader.read(file.name, file.data))
        except SourceUnreadable as exc:
            failed = exc
        except Exception as exc:  # noqa: BLE001 — 한 파일의 예상 밖 오류가 다른 파일을 막지 않는다
            logger.warning("sources.read_failed error=%s", type(exc).__name__)
            failed = SourceUnreadable("unreadable")
        return SourceResult(name=file.name, code=failed.code, message=failed.message)
