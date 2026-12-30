"""정책브리핑 보도자료(www.korea.kr) — 모든 부처의 보도자료를 기간과 검색어로 찾는다.

이용 조건은 글마다 붙는다: "텍스트에 한하여 공공누리 제N유형". 설정한 유형(기본 제1유형)이 아니면
글을 읽지 않고 제목·날짜·링크만 준다. 본문까지 찾는 검색이라 철도를 한 번 언급한 글도 나온다 —
제목으로 거른다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urljoin, urlsplit

from rra.adapters.sources.korail_web._html import Node, parse_html
from rra.adapters.sources.periodical._attachments import Attached
from rra.adapters.sources.periodical._press import PressOptions, PressSource
from rra.adapters.sources.periodical._source import Got, bad_answer
from rra.adapters.sources.periodical._text import has_any, source_date
from rra.domain.models.periodical import FoundItem

BASE = "https://www.korea.kr"
PER_PAGE = 20
_TOTAL = re.compile(r"검색결과\s*총\s*([\d,]+)\s*건")
_LICENSE = re.compile(r"공공누리\s*제\s*(\d)\s*유형")
_ID = re.compile(r"\d{1,12}")


class KoreaKrOptions(PressOptions):
    search_words: tuple[str, ...] = ("철도",)
    skip_agencies: tuple[str, ...] = ()
    read_last: tuple[str, ...] = ()  # 다른 자료원에서도 글을 읽는 부처 — 시간이 남을 때 읽는다
    licenses: tuple[int, ...] = (1,)  # 글을 읽어도 되는 공공누리 유형


@dataclass(frozen=True)
class Row:
    id: str
    title: str
    day: str
    agency: str


def _line(node: Node | None) -> str:
    return " ".join(node.text().split()) if node is not None else ""


def parse_list(html: str) -> tuple[list[Row], int]:
    root = parse_html(html)
    box = root.find(cls="list_type")
    total = _TOTAL.search(" ".join(root.text().split()))
    if box is None or total is None:
        raise bad_answer()
    rows: list[Row] = []
    for li in box.find_all("li"):
        link = li.find("a")
        href = link.attrs.get("href", "") if link is not None else ""
        if "pressReleaseView.do" not in href:
            continue
        news_id = parse_qs(urlsplit(href).query).get("newsId", [""])[0]
        source = li.find(cls="source")
        cells = [_line(s) for s in source.find_all("span")] if source is not None else []
        title = _line(li.find("strong"))
        if _ID.fullmatch(news_id) and title:
            day, agency = (cells + ["", ""])[:2]
            rows.append(Row(id=news_id, title=title[:300], day=day, agency=agency))
    count = int(total[1].replace(",", ""))
    if count and not rows:
        raise bad_answer()
    return rows, count


@dataclass(frozen=True)
class View:
    body: str
    files: list[Attached]
    license: int | None


def parse_view(html: str) -> View:
    root = parse_html(html)
    article = root.find(cls="article_body")
    if article is None:
        raise bad_answer()
    body = article.find(cls="view_cont") or article
    lines = [ln for ln in body.text().splitlines() if "보도자료를 전재하여 제공함을" not in ln]
    files: dict[str, Attached] = {}
    head = root.find(cls="filedown")
    for a in head.find_all("a") if head is not None else []:
        href = a.attrs.get("href", "")
        file_id = parse_qs(urlsplit(href).query).get("fileId", [""])[0]
        if "/common/download.do" in href and file_id and file_id not in files:
            files[file_id] = Attached(_line(a), urljoin(BASE, href))
    mark = _LICENSE.search(" ".join(root.text().split()))
    return View("\n".join(lines).strip(), list(files.values()), int(mark[1]) if mark else None)


def view_url(news_id: str) -> str:
    return f"{BASE}/briefing/pressReleaseView.do?newsId={news_id}"


class KoreaKrSource(PressSource[KoreaKrOptions]):
    Options = KoreaKrOptions
    hosts = ("www.korea.kr",)

    def normalize(self, lane: str, row: Row) -> FoundItem | None:
        if has_any(row.agency, self.options.skip_agencies):
            return None
        if has_any(row.title, self.options.skip_words) or not self.is_rail(row.title):
            return None
        return self.item(
            lane,
            title=row.title,
            outlet=row.agency or self.label,
            published=source_date(row.day),
            url=view_url(row.id),
        )

    async def _find(self, lane, period, fields, got: Got) -> None:
        seen: set[str] = set()
        for word in self.options.search_words:
            for page in range(1, self.options.max_pages + 1):
                params = {
                    "startDate": period.start.isoformat(),
                    "endDate": period.end.isoformat(),
                    "srchWord": word,
                    "pageIndex": page,
                }
                rows, total = parse_list(
                    await self.html(f"{BASE}/briefing/pressReleaseList.do", params)
                )
                for row in rows:
                    if row.id not in seen:
                        seen.add(row.id)
                        if item := self.normalize(lane, row):
                            got.items.append(item)
                if page * PER_PAGE >= total or not rows:
                    break
            else:
                got.capped = True
        await self.fill_texts(got, last=lambda i: has_any(i.outlet, self.options.read_last))

    async def _read(self, url: str) -> str:
        news_id = parse_qs(urlsplit(url).query).get("newsId", [""])[0]
        if not _ID.fullmatch(news_id):
            return ""
        view = parse_view(await self.html(view_url(news_id)))
        if view.license not in self.options.licenses:
            return ""
        return await self.press_text(view.body, view.files)
