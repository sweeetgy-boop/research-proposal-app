"""국토교통부 보도자료 — 기간과 분야("도로철도")로 목록을 받는다. 본문은 첨부에만 있다.

이용 조건: 보도자료 목록 아래에 "공공누리에 따라 누구나 이용할 수 있습니다"(2026-12-30 확인).
첫 요청에 쿠키를 주고 같은 주소로 한 번 넘긴다 — 받은 쿠키를 돌려주는 보통의 접속이면 된다.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urljoin, urlsplit

from rra.adapters.sources.korail_web._html import parse_html
from rra.adapters.sources.molit._html import MolitRow, parse_detail, parse_list
from rra.adapters.sources.periodical._attachments import Attached
from rra.adapters.sources.periodical._press import PressOptions, PressSource
from rra.adapters.sources.periodical._source import Got, bad_answer
from rra.adapters.sources.periodical._text import has_any, source_date
from rra.domain.models.periodical import FoundItem

BASE = "https://www.molit.go.kr/USR/NEWS/m_71"
PER_PAGE = 10


class MolitOptions(PressOptions):
    section: str = "p_sec_4"  # 도로철도
    road_words: tuple[str, ...] = ()  # 제목에 이것만 있으면 도로 소식 — 뺀다


def parse_press_list(html: str, page_url: str) -> tuple[list[MolitRow], int]:
    """(행, 전체 건수). 목록 표나 건수가 없으면 모양이 바뀐 것이다."""
    if parse_html(html).find("table", cls="bd_tbl") is None:
        raise bad_answer()
    rows, total, _last = parse_list(html, page_url)
    if total is None or (total and not rows):
        raise bad_answer()
    return rows, total


def parse_files(html: str, page_url: str) -> list[Attached]:
    """첨부 — HWPX 와 PDF 가 서로 다른 내려받기 주소로 걸려 있다."""
    files = [Attached(n, u) for n, u in parse_detail(html, page_url).attachments]
    box = parse_html(html).find("ul", cls="bd_view_ul_info")
    for a in box.find_all("a") if box is not None else []:
        url = urljoin(page_url, a.attrs.get("href", ""))
        if urlsplit(url).path.endswith("/DWN.jsp"):
            files.append(Attached(parse_qs(urlsplit(url).query).get("fileName", [""])[0], url))
    return files


def view_url(row_id: str) -> str:
    return f"{BASE}/dtl.jsp?id={row_id}"


class MolitPressSource(PressSource[MolitOptions]):
    Options = MolitOptions
    hosts = ("www.molit.go.kr",)

    def normalize(self, lane: str, row: MolitRow) -> FoundItem | None:
        """철도 말이 있으면 싣고, 없으면 도로 말이 있을 때만 뺀다 — "경의중앙선 …" 같은 제목을
        놓치지 않게 모르는 것은 담당자에게 보인다."""
        if not row.title or has_any(row.title, self.options.skip_words):
            return None
        if not self.is_rail(row.title) and has_any(row.title, self.options.road_words):
            return None
        return self.item(
            lane, title=row.title, published=source_date(row.posted or ""), url=view_url(row.id)
        )

    async def _find(self, lane, period, fields, got: Got) -> None:
        for page in range(1, self.options.max_pages + 1):
            params = {
                "search_regdate_s": period.start.isoformat(),
                "search_regdate_e": period.end.isoformat(),
                "search_section": self.options.section,
                "lcmspage": page,
            }
            rows, total = parse_press_list(await self.html(f"{BASE}/lst.jsp", params), BASE + "/")
            known = {i.url for i in got.items}
            new = [i for r in rows if (i := self.normalize(lane, r)) and i.url not in known]
            got.items += new
            if page * PER_PAGE >= total or not rows:
                break
        else:
            got.capped = True
        await self.fill_texts(got)

    async def _read(self, url: str) -> str:
        parts = urlsplit(url)
        row_id = parse_qs(parts.query).get("id", [""])[0]
        if not re.fullmatch(r"\d{1,12}", row_id):
            return ""
        page = view_url(row_id)
        html = await self.html(page)
        if parse_html(html).find(cls="bd_view") is None:
            raise bad_answer()
        body = parse_detail(html, page).body  # 담당부서 칸은 쓰지 않는다
        return await self.press_text(body, parse_files(html, page))
