"""GOV.UK 기관의 새 글(Atom) — 영국 철도사고조사국(RAIB). 이용 조건: OGL v3
(https://www.gov.uk/help/terms-conditions).

목록의 `updated` 는 고친 날이라 발행일로 쓰지 않는다. 글마다 콘텐츠 API(`/api/content/…`)의
`first_published_at` 을 본다 — 확인하지 못하면 날짜를 모르는 것으로 둔다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from pydantic import Field

from rra.adapters.sources import _xml
from rra.adapters.sources.korail_web._html import parse_html
from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    bad_answer,
    inside,
    reason_of,
)
from rra.adapters.sources.periodical._text import clean_english, cut, has_any, source_date
from rra.domain.models.periodical import SourceDate

BASE = "https://www.gov.uk"
_PATH = re.compile(r"/[a-z0-9][a-z0-9/_-]{0,400}")


class GovUkOptions(SourceOptions):
    organisation: str = Field(pattern=r"^[a-z0-9-]{2,120}$")


@dataclass(frozen=True)
class Entry:
    title: str
    path: str
    updated: SourceDate


def parse_feed(body: bytes) -> list[Entry]:
    try:
        root = _xml.parse(body)
    except _xml.XmlResponseError:
        raise bad_answer() from None
    if _xml.local(root.tag) != "feed":
        raise bad_answer()
    out: list[Entry] = []
    for entry in _xml.find_records(root, "entry"):
        link = next((c.get("href") or "" for c in entry if _xml.local(c.tag) == "link"), "")
        parts = urlsplit(link)
        title = _xml.text(next((c for c in entry if _xml.local(c.tag) == "title"), None))
        updated = _xml.text(next((c for c in entry if _xml.local(c.tag) == "updated"), None))
        if title and parts.hostname == "www.gov.uk" and _PATH.fullmatch(parts.path):
            out.append(Entry(title[:300], parts.path, source_date(updated)))
    return out


def parse_content(data: Any) -> tuple[SourceDate, str]:
    """콘텐츠 API 답 → (처음 발행한 날, 글)."""
    details = data.get("details") if isinstance(data, dict) else None
    if not isinstance(details, dict):
        raise bad_answer()
    body = details.get("body")
    if isinstance(body, list):  # [{content_type, content}] 꼴로 오는 글도 있다
        body = next(
            (
                b.get("content")
                for b in body
                if isinstance(b, dict) and "html" in str(b.get("content_type"))
            ),
            "",
        )
    text = clean_english(parse_html(body).text()) if isinstance(body, str) else ""
    return source_date(str(data.get("first_published_at") or "")), text


class GovUkSource(PeriodicalSource[GovUkOptions]):
    Options = GovUkOptions
    hosts = ("www.gov.uk",)

    async def _content(self, path: str) -> tuple[SourceDate, str]:
        return parse_content(await self.json(f"{BASE}/api/content{path}"))

    async def _find(self, lane, period, fields, got: Got) -> None:
        feed = f"{BASE}/government/organisations/{self.options.organisation}.atom"
        entries = parse_feed(await self.get(feed))
        days = [e.updated.value for e in entries if e.updated.value]
        got.capped = bool(days) and min(days) > period.start
        for e in entries:
            # 고친 날이 기간보다 앞이면 발행일도 앞이다 — 묻지 않는다
            if e.updated.value and e.updated.value < period.start:
                continue
            if has_any(e.title, self.options.skip_words):
                continue
            try:
                published, text = await self._content(e.path)
            except Exception as exc:
                if reason_of(exc) != "bad_answer":
                    raise
                published, text = SourceDate(), ""
            item = self.item(
                lane,
                title=e.title,
                published=published,
                url=f"{BASE}{e.path}",
                text=cut(text, self.options.text_chars),
            )
            if inside(item, period):
                _keep_longer(got, item)

    async def _read(self, url: str) -> str:
        path = urlsplit(url).path
        if not _PATH.fullmatch(path):
            return ""
        return cut((await self._content(path))[1], self.options.text_chars)


def _keep_longer(got: Got, item) -> None:
    """같은 보고서가 알림과 보고서 쪽 두 줄로 온다 — 글이 긴 쪽 하나만 둔다."""
    for i, known in enumerate(got.items):
        if known.title == item.title:
            if len(item.text) > len(known.text):
                got.items[i] = item
            return
    got.items.append(item)
