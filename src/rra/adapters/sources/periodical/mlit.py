"""일본 국토교통성 철도국 보도발표 — 목록 한 쪽에 여러 달치가 있다. 글은 각 쪽에 있다.

이용 조건: 공공데이터 이용규약 PDL1.0 — 출처를 적고, 가공하면 그 사실도 적는다
(https://www.mlit.go.jp/link.html). robots.txt 는 없다(404).
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from rra.adapters.sources.korail_web._html import Node, parse_html
from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    bad_answer,
    feed_is_short,
    inside,
)
from rra.adapters.sources.periodical._text import clean_japanese, cut, has_any, source_date

LIST = "https://www.mlit.go.jp/report/press/tetsudo_news.html"
_VIEW = re.compile(r"/report/press/[A-Za-z0-9_]+\.html")


def parse_list(html: str) -> list[tuple[str, str, str]]:
    """[(날짜, 제목, 주소)] — `dt` 의 날짜가 다음 `dt` 까지의 `dd` 모두에 걸린다."""
    box = parse_html(html).find(cls="indexPressRelease01")
    dl = box.find("dl") if box is not None else None
    if dl is None:
        raise bad_answer()
    rows: list[tuple[str, str, str]] = []
    day = ""
    for node in dl.children:
        if not isinstance(node, Node):
            continue
        if node.tag == "dt":
            day = node.text()
        elif node.tag == "dd" and (a := node.find("a")) is not None:
            url = urljoin(LIST, a.attrs.get("href", ""))
            title = " ".join(a.text().split())
            if title and _VIEW.fullmatch(urlsplit(url).path):
                rows.append((day, title, url))
    if not rows:
        raise bad_answer()
    return rows


def parse_view(html: str) -> str:
    box = parse_html(html).find(id="contents")
    if box is None:
        raise bad_answer()
    return clean_japanese(box.text().split("添付資料")[0])


class MlitSource(PeriodicalSource[SourceOptions]):
    hosts = ("www.mlit.go.jp",)

    async def _find(self, lane, period, fields, got: Got) -> None:
        found = [
            self.item(lane, title=title, published=source_date(day), url=url)
            for day, title, url in parse_list(await self.html(LIST))
        ]
        got.capped = feed_is_short(found, period)
        got.items = [
            i for i in found if inside(i, period) and not has_any(i.title, self.options.skip_words)
        ]
        await self.fill_texts(got)

    async def _read(self, url: str) -> str:
        path = urlsplit(url).path
        if not _VIEW.fullmatch(path):
            return ""
        text = parse_view(await self.html(f"https://www.mlit.go.jp{path}"))
        return cut(text, self.options.text_chars)
