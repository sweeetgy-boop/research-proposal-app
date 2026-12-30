"""본문이 첨부에만 있는 우리말 보도자료 — 국토교통부·정책브리핑이 함께 쓴다."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

from pydantic import Field

from rra.adapters.sources.periodical._attachments import Attached, AttachmentReader, in_order
from rra.adapters.sources.periodical._source import PeriodicalSource, SourceOptions
from rra.adapters.sources.periodical._text import clean_korean, cut, has_any

MIN_CHARS = 80  # 이보다 짧은 쪽 글은 "자세한 내용은 첨부파일" 같은 안내다
MAX_TRIES = 2  # 한 글에서 열어 보는 첨부의 수


class PressOptions(SourceOptions):
    rail_words: tuple[str, ...] = ()  # 제목에 있으면 철도 소식
    max_pages: int = Field(default=5, ge=1, le=50)
    max_file_mb: float = Field(default=30, gt=0, le=200)


P = TypeVar("P", bound=PressOptions)


class PressSource(PeriodicalSource[P]):
    Options = PressOptions

    def __init__(self, spec, *, reader: AttachmentReader, **kw):
        self.reader = reader
        super().__init__(spec, **kw)

    def _max_response_bytes(self) -> int:
        return int(self.options.max_file_mb * 1024 * 1024)

    def is_rail(self, title: str) -> bool:
        return has_any(title, self.options.rail_words)

    async def press_text(self, body: str, files: Sequence[Attached]) -> str:
        text = clean_korean(body)
        if len(text) < MIN_CHARS:
            for f in in_order(files)[:MAX_TRIES]:
                text = clean_korean(await self.reader.text(f.fmt, await self.get(f.url)))
                if len(text) >= MIN_CHARS:
                    break
            else:
                text = ""
        return cut(text, self.options.text_chars)
