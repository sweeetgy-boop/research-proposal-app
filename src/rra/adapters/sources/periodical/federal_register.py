"""미국 연방관보 API — 연방철도청(FRA)의 규칙·규칙안·공고.

이용 조건(원문 확인 2026-12-30): 1 CFR 2.6 "Any person may reproduce or republish, without
restriction, any material appearing in any regular or special edition of the Federal Register."
https://www.govinfo.gov/content/pkg/CFR-2024-title1-vol1/xml/CFR-2024-title1-vol1-sec2-6.xml

글은 API 가 주는 요약(abstract)과 조치·시행일 칸이다. 문서 쪽(HTML·전문)은 자동 접근을 사람 확인으로
넘기므로 받지 않는다.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from pydantic import Field

from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    bad_answer,
)
from rra.adapters.sources.periodical._text import clean_english, cut, has_any, source_date
from rra.domain.models.periodical import FoundItem

API = "https://www.federalregister.gov/api/v1/documents"
FIELDS = (
    "document_number",
    "title",
    "type",
    "abstract",
    "action",
    "dates",
    "effective_on",
    "comments_close_on",
    "publication_date",
    "html_url",
)
_NUMBER = re.compile(r"/documents/\d{4}/\d{2}/\d{2}/([A-Za-z0-9-]{4,30})/")


class FederalRegisterOptions(SourceOptions):
    agencies: tuple[str, ...] = Field(min_length=1)
    per_page: int = Field(default=100, ge=1, le=1000)


def text_of(doc: dict[str, Any]) -> str:
    """규칙안과 최종 규칙이 섞이지 않게 문서의 종류와 조치를 글 앞에 둔다."""
    rows = (
        ("Document type", doc.get("type")),
        ("Action", doc.get("action")),
        ("Dates", doc.get("dates")),
        ("Effective on", doc.get("effective_on")),
        ("Comments close on", doc.get("comments_close_on")),
    )
    head = [f"{k}: {' '.join(str(v).split())}" for k, v in rows if v]
    return clean_english("\n".join([*head, str(doc.get("abstract") or "")]))


class FederalRegisterSource(PeriodicalSource[FederalRegisterOptions]):
    Options = FederalRegisterOptions
    hosts = ("www.federalregister.gov",)

    def normalize(self, lane: str, doc: dict[str, Any]) -> FoundItem | None:
        title = " ".join(str(doc.get("title") or "").split())
        url = str(doc.get("html_url") or "")
        if not title or not _NUMBER.search(url) or has_any(title, self.options.skip_words):
            return None
        return self.item(
            lane,
            title=title[:1000],
            published=source_date(str(doc.get("publication_date") or "")),
            url=url,
            text=cut(text_of(doc), self.options.text_chars),
        )

    async def _find(self, lane, period, fields, got: Got) -> None:
        params = [("conditions[agencies][]", a) for a in self.options.agencies]
        params += [
            ("conditions[publication_date][gte]", period.start.isoformat()),
            ("conditions[publication_date][lte]", period.end.isoformat()),
            ("per_page", str(self.options.per_page)),
            ("order", "newest"),
            *(("fields[]", f) for f in FIELDS),
        ]
        page, received = 1, 0
        while True:
            data = await self.json(f"{API}.json", [*params, ("page", str(page))])
            count, rows = data.get("count"), data.get("results", [])  # 0건이면 results 칸이 없다
            if not isinstance(count, int) or not isinstance(rows, list) or (count and not rows):
                raise bad_answer()
            got.items += [i for r in rows if isinstance(r, dict) and (i := self.normalize(lane, r))]
            received += len(rows)
            if received >= count:
                return
            if len(got.items) >= self.options.max_items:
                got.capped = True
                return
            page += 1

    async def _read(self, url: str) -> str:
        m = _NUMBER.search(urlsplit(url).path)
        if m is None:
            return ""
        doc = await self.json(f"{API}/{m[1]}.json", [("fields[]", f) for f in FIELDS])
        return cut(text_of(doc), self.options.text_chars)
