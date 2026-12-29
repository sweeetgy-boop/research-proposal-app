"""보고서 읽기 포트의 가짜 (ADR 0135) — 파일을 열지 않는다. 다음 기능의 시험이 쓴다.

reader = FakeSourceReader({b"one": read_of("제 1 장 서론", "본문")}, errors={b"no": "encrypted"})
"""

from __future__ import annotations

from rra.application.ports.source_reader import SourceUnreadable
from rra.domain.models.source_doc import SourceRead
from rra.domain.models.source_raw import RawPara, RawSource, StructureSettings
from rra.domain.rules import source_structure


def read_of(*lines: str) -> SourceRead:
    """글 몇 줄 → 읽은 결과. 진짜와 같은 규칙으로 조각을 낸다."""
    raw = RawSource(items=[RawPara(text=line) for line in lines])
    return SourceRead(doc=source_structure.assemble(raw, "hwpx", StructureSettings()), images={})


class FakeSourceReader:
    def __init__(
        self,
        files: dict[bytes, SourceRead] | None = None,
        errors: dict[bytes, str] | None = None,
    ):
        self.files, self.errors = files or {}, errors or {}
        self.names: list[str] = []

    async def read(self, name: str, data: bytes) -> SourceRead:
        self.names.append(name)
        if not data:
            raise SourceUnreadable("empty")
        if name.rsplit(".", 1)[-1].lower() not in ("hwpx", "hwp", "pdf", "docx"):
            raise SourceUnreadable("unsupported")
        if data in self.errors:
            raise SourceUnreadable(self.errors[data])
        if data not in self.files:
            raise SourceUnreadable("damaged")
        return self.files[data].model_copy(deep=True)
