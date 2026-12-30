"""영국 철도도로청(ORR) 소식 RSS — 최신 10건, 글이 목록 안에 다 있다. 이용 조건: OGL, 로고 제외
(https://www.orr.gov.uk/terms-and-conditions).
"""

from __future__ import annotations

from dataclasses import dataclass
from email.utils import parsedate_to_datetime

from rra.adapters.sources import _xml
from rra.adapters.sources.korail_web._html import Node, parse_html
from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    bad_answer,
    feed_is_short,
    inside,
)
from rra.adapters.sources.periodical._text import clean_english, cut, has_any
from rra.domain.models.periodical import SourceDate

FEED = "https://www.orr.gov.uk/rss.xml"
_PAGE = "https://www.orr.gov.uk/"


@dataclass(frozen=True)
class Row:
    title: str
    url: str
    published: SourceDate
    text: str


def rss_date(raw: str) -> SourceDate:
    try:
        return SourceDate(raw=raw[:60], value=parsedate_to_datetime(raw).date(), precision="day")
    except (ValueError, TypeError):
        return SourceDate(raw=raw[:60])


def _body(html: str) -> str:
    root = parse_html(html)
    body: Node = root.find(cls="field--name-body") or root
    for node in body.iter():
        if node.classes() & {"orr-share-links", "field__label", "visually-hidden"}:
            node.children = []
    return clean_english(body.text())


def parse_feed(body: bytes) -> list[Row]:
    try:
        root = _xml.parse(body)
    except _xml.XmlResponseError:
        raise bad_answer() from None
    if _xml.local(root.tag) != "rss":
        raise bad_answer()
    rows: list[Row] = []
    for item in _xml.find_records(root, "item"):
        # 작성자(dc:creator) 칸은 읽지 않는다
        cell = {
            _xml.local(c.tag): "".join(c.itertext()).strip()
            for c in item
            if _xml.local(c.tag) in ("title", "link", "pubDate", "description")
        }
        title, url = " ".join(cell.get("title", "").split()), cell.get("link", "")
        if title and url.startswith(_PAGE):
            rows.append(
                Row(
                    title[:300],
                    url,
                    rss_date(cell.get("pubDate", "")),
                    _body(cell.get("description", "")),
                )
            )
    return rows


class OrrSource(PeriodicalSource[SourceOptions]):
    hosts = ("www.orr.gov.uk",)

    async def _find(self, lane, period, fields, got: Got) -> None:
        found = [
            self.item(
                lane,
                title=r.title,
                published=r.published,
                url=r.url,
                text=cut(r.text, self.options.text_chars),
            )
            for r in parse_feed(await self.get(FEED))
        ]
        got.capped = feed_is_short(found, period)
        got.items = [
            i for i in found if inside(i, period) and not has_any(i.title, self.options.skip_words)
        ]

    async def _read(self, url: str) -> str:
        """목록에 아직 있으면 그 글. 밀려났으면 빈 글 — 저장한 요약과 수로 쓴다."""
        rows = parse_feed(await self.get(FEED))
        return next((cut(r.text, self.options.text_chars) for r in rows if r.url == url), "")
