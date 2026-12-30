"""KIPRIS Plus 특허·실용신안 — 공개일이나 등록일이 기간 안인 것.

항목별 검색(`getAdvancedSearch`)에 `openDate`·`registerDate` 를 "YYYYMMDD~YYYYMMDD" 로 준다.
2026-12-21~27 로 실제로 물어 날짜 질의와 답의 모양을 확인했다(60건). 답으로 온 날짜는 다시 보고 기간
밖이면 버린다. 출원일은 발행일로 쓰지 않는다.
분류(`ipc`)로 온 것은 그대로 싣는다. 낱말(`words`)은 본문 어디에 스쳐도 걸리므로, 그렇게만 온 것은
제목이나 요약이 철도를 뚜렷이 말할 때만 싣는다.
발명자 칸은 읽지 않고, 출원인은 기관 이름만 글에 남긴다.
"""

from __future__ import annotations

import re
from typing import Any, Protocol

from pydantic import Field, SecretStr

from rra.adapters.sources import _xml
from rra.adapters.sources.kipris import normalize_ipc, normalize_patent
from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    Trouble,
    bad_answer,
    inside,
)
from rra.adapters.sources.periodical._text import cut, has_any, source_date
from rra.domain.models.periodical import FoundItem

API = "https://plus.kipris.or.kr/kipo-api/kipi/patUtiModInfoSearchSevice/getAdvancedSearch"
# (요청 칸, 응답 칸, 매체로 적는 이름)
KINDS = (("openDate", "openDate", "공개특허공보"), ("registerDate", "registerDate", "등록특허공보"))
OWNERS = "출원인: "
_LINK = re.compile(r"https://doi\.org/10\.8080/(\d{13})")
_OK = frozenset({"", "0", "00", "000", "20"})  # 20 = 결과 없음
_NO_RIGHT = frozenset({"30", "31", "32"})  # 등록되지 않은 키·기한 지남·주소
_LIMIT = frozenset({"22"})


class Counter(Protocol):
    def try_spend(self, n: int = 1) -> bool: ...


class KiprisOptions(SourceOptions):
    ipc: tuple[str, ...] = ()
    words: tuple[str, ...] = ()
    rows: int = Field(default=100, ge=1, le=100)
    max_pages: int = Field(default=3, ge=1, le=20)


def parse_answer(body: bytes) -> tuple[list[dict[str, str]], int]:
    try:
        root = _xml.parse(body)
    except _xml.XmlResponseError:
        raise bad_answer() from None
    code = _xml.first_text(root, "resultCode", "returnReasonCode", "errorCode")
    if code in _NO_RIGHT:
        raise Trouble("refused")
    if code in _LIMIT:
        raise Trouble("quota")
    if code not in _OK or _xml.local(root.tag) != "response":
        raise bad_answer()
    rows = [_xml.flatten(r) for r in _xml.find_records(root, "item")]
    total = _xml.first_text(root, "totalCount")
    count = int(total) if total.isdigit() else len(rows)
    if code != "20" and count and not rows:
        raise bad_answer()
    return rows, count


class KiprisPeriodSource(PeriodicalSource[KiprisOptions]):
    Options = KiprisOptions
    hosts = ("plus.kipris.or.kr",)
    check_robots = False

    def __init__(self, spec, *, api_key: SecretStr | None, counter: Counter | None = None, **kw):
        self._key = api_key
        self._counter = counter  # 실시간 검색과 함께 쓰는 하루 호출 수
        super().__init__(spec, **kw)

    def normalize(self, lane: str, rec: dict[str, str], cell: str, outlet: str) -> FoundItem | None:
        try:
            doc = normalize_patent(rec, ())
        except ValueError:
            return None
        if has_any(doc.title, self.options.skip_words):
            return None
        owners = ", ".join(doc.raw["applicants"])
        head = f"{OWNERS}{owners}\n" if owners else ""
        return self.item(
            lane,
            title=doc.title,
            outlet=outlet,
            published=source_date(rec.get(cell, "")),
            url=f"https://doi.org/10.8080/{doc.application_no}",
            text=cut(head + (doc.abstract or ""), self.options.text_chars),
        )

    def _rail(self, item: FoundItem) -> bool:
        """출원인 줄은 보지 않는다 — 이름에 "철도"가 든 기관의 다른 특허가 걸린다."""
        body = item.text
        if body.startswith(OWNERS):
            body = body.partition("\n")[2]
        return self.about_rail(item.title, body)

    async def _ask(self, params: dict[str, Any]) -> tuple[list[dict[str, str]], int]:
        if self._key is None:
            raise Trouble("no_key")
        if self._counter is not None and not self._counter.try_spend(1):
            raise Trouble("quota")
        return parse_answer(
            await self.get(API, {**params, "ServiceKey": self._key.get_secret_value()})
        )

    async def _find(self, lane, period, fields, got: Got) -> None:
        span = f"{period.start:%Y%m%d}~{period.end:%Y%m%d}"
        topics = [{"ipcNumber": c} for code in self.options.ipc if (c := normalize_ipc(code))]
        topics += [{"word": w} for w in self.options.words]
        seen: set[str] = set()
        for ask_cell, answer_cell, outlet in KINDS:
            for topic in topics:
                for page in range(1, self.options.max_pages + 1):
                    rows, total = await self._ask(
                        {
                            **topic,
                            ask_cell: span,
                            "patent": "true",
                            "utility": "true",
                            "numOfRows": self.options.rows,
                            "pageNo": page,
                        }
                    )
                    for rec in rows:
                        item = self.normalize(lane, rec, answer_cell, outlet)
                        if item and "word" in topic and not self._rail(item):
                            continue  # 다른 질의(분류)로 오면 그때 싣는다
                        if item and item.url not in seen and inside(item, period):
                            seen.add(item.url)
                            got.items.append(item)
                    if page * self.options.rows >= total or not rows:
                        break
                else:
                    got.capped = True

    async def _read(self, url: str) -> str:
        m = _LINK.fullmatch(url)
        if m is None:
            return ""
        rows, _total = await self._ask({"applicationNumber": m[1], "numOfRows": 1, "pageNo": 1})
        rec = next((r for r in rows if r.get("applicationNumber") == m[1]), None)
        item = self.normalize(self.lanes[0], rec, "openDate", "") if rec else None
        return item.text if item else ""
