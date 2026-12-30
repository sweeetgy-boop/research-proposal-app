"""OpenAlex 논문 — 발행일이 기간 안이고 **날짜까지 아는** 것만(`publication_date_precision:day`).

OpenAlex 는 모르는 월·일을 1로 채워 준다. 그 조건 없이 물으면 1월 1일이 든 주에 연도만 아는 논문이
쏟아진다. 저자 칸은 받지 않는다. 국내·국외는 저자 소속의 나라로 가른다(한국 기관이 하나라도 있으면
국내). 분야의 검색어는 더하지 않는다 — "turnout"(투표율)·"ballast"(배) 같은 말이 다른 분야를
데려온다. 철도 학술지는 검색어 없이도 받는다.
데이터 이용 조건: CC0.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from rra.adapters.sources.openalex import normalize_work
from rra.adapters.sources.periodical._source import (
    Got,
    PeriodicalSource,
    SourceOptions,
    bad_answer,
)
from rra.adapters.sources.periodical._text import cut, has_any, source_date
from rra.domain.models.periodical import FoundItem, SourceDate

API = "https://api.openalex.org/works"
SELECT = (
    "id,doi,display_name,publication_date,publication_date_precision,abstract_inverted_index,"
    "primary_location,type,language"
)
_DOI = re.compile(r"https://doi\.org/(10\.\d{4,9}/\S{1,300})")
_WORK = re.compile(r"https://openalex\.org/(W\d{1,15})")
_NOTICE = re.compile(r"(?:Copyright\s*)?(?:©|\([cC]\)\s*(?=20\d\d)).{0,300}$", re.DOTALL)
_LATIN = re.compile(r"[A-Za-z][A-Za-z0-9 -]{1,60}")


class LaneOptions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    country: str = Field(default="kr", pattern=r"^[a-z]{2}$")
    inside_country: bool  # 참이면 그 나라 기관의 저자가 있는 것, 거짓이면 없는 것
    core_only: bool = True  # 핵심 학술지 목록에 든 것만 — 관련 없는 글이 줄어든다
    need_abstract: bool = True


class OpenAlexOptions(SourceOptions):
    words: tuple[str, ...] = Field(min_length=1)
    journals: tuple[str, ...] = ()  # ISSN — 검색어에 걸리지 않아도 싣는 철도 학술지
    by_lane: dict[str, LaneOptions]
    per_page: int = Field(default=200, ge=1, le=200)


def search_expr(words: tuple[str, ...]) -> str:
    """낱말마다 따옴표로 묶어 OR — 쉼표·막대는 거르기 문법이라 넣지 않는다."""
    clean = dict.fromkeys(" ".join(w.split()) for w in words if _LATIN.fullmatch(w.strip()))
    return "(" + " OR ".join(f'"{w}"' for w in clean) + ")"


def without_notice(abstract: str) -> str:
    """초록 끝의 저작권 줄("© 2026 저자 이름 …")을 뺀다 — 저자 이름이 드는 자리다."""
    return _NOTICE.sub("", abstract).strip()


class OpenAlexPeriodSource(PeriodicalSource[OpenAlexOptions]):
    Options = OpenAlexOptions
    hosts = ("api.openalex.org",)
    check_robots = False

    def __init__(self, spec, *, api_key: SecretStr | None = None, **kw):
        self._key = api_key
        super().__init__(spec, **kw)
        if missing := set(self.lanes) - set(self.options.by_lane):
            raise ValueError(f"{self.id}: by_lane 에 없는 갈래 {sorted(missing)}")

    def normalize(self, lane: str, work: dict[str, Any]) -> FoundItem | None:
        try:
            doc = normalize_work(work)  # 저자 칸은 받지 않았으므로 비어 있다
        except ValueError:
            return None
        if has_any(doc.title, self.options.skip_words):
            return None
        raw = str(work.get("publication_date") or "")
        sure = work.get("publication_date_precision")
        day = source_date(raw)
        if day.value is None or sure not in ("day", "month", "year"):
            day = SourceDate(raw=raw[:60])
        else:
            day = day.model_copy(update={"precision": sure})
        url = f"https://doi.org/{doc.doi}" if doc.doi else str(work.get("id") or "")
        return self.item(
            lane,
            title=doc.title,
            outlet=str(doc.raw.get("venue") or "")[:300],
            published=day,
            url=url,
            text=cut(without_notice(doc.abstract or ""), self.options.text_chars),
        )

    async def _json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        if self._key is not None:
            params = {**params, "api_key": self._key.get_secret_value()}
        return await self.json(url, params)

    async def _find(self, lane, period, fields, got: Got) -> None:
        o = self.options
        how = o.by_lane[lane]
        country = f"{'' if how.inside_country else '!'}{how.country}"
        base = [
            f"from_publication_date:{period.start.isoformat()}",
            f"to_publication_date:{period.end.isoformat()}",
            "publication_date_precision:day",
            "type:article",
            "is_retracted:false",
            f"authorships.institutions.country_code:{country}",
        ]
        if how.need_abstract:
            base.append("has_abstract:true")
        asks = []
        if o.journals:  # 철도 학술지의 논문이 먼저 실린다
            asks.append([*base, "primary_location.source.issn:" + "|".join(o.journals)])
        core = ["primary_location.source.is_core:true"] if how.core_only else []
        asks.append([*base, *core, f"title_and_abstract.search:{search_expr(o.words)}"])
        seen: set[str] = set()
        for filters in asks:
            await self._collect(lane, ",".join(filters), got, seen, by_word=filters is asks[-1])

    async def _collect(
        self, lane: str, filters: str, got: Got, seen: set[str], *, by_word: bool
    ) -> None:
        page, received = 1, 0
        while True:
            params = {
                "filter": filters,
                "select": SELECT,
                "per-page": self.options.per_page,
                "page": page,
            }
            if by_word:  # 상한에 닿아도 관련 낮은 것부터 빠지게. 검색어가 있을 때만 되는 정렬이다
                params["sort"] = "relevance_score:desc"
            data = await self._json(API, params)
            rows, meta = data.get("results"), data.get("meta")
            count = meta.get("count") if isinstance(meta, dict) else None
            if not isinstance(rows, list) or not isinstance(count, int) or (count and not rows):
                raise bad_answer()
            for work in rows:
                key = str(work.get("id")) if isinstance(work, dict) else ""
                if not key or key in seen or not (item := self.normalize(lane, work)):
                    continue
                # 낱말로 온 것은 초록에 스치기만 해도 걸린다. 철도 학술지의 것은 그대로 싣는다
                if not by_word or self.about_rail(item.title, item.text):
                    seen.add(key)
                    got.items.append(item)
            received += len(rows)
            if received >= count:
                return
            if len(got.items) >= self.options.max_items:
                got.capped = True
                return
            page += 1

    async def _read(self, url: str) -> str:
        if m := _DOI.fullmatch(url):
            target = f"{API}/https://doi.org/{m[1]}"
        elif m := _WORK.fullmatch(url):
            target = f"{API}/{m[1]}"
        else:
            return ""
        item = self.normalize(self.lanes[0], await self._json(target, {"select": SELECT}))
        return item.text if item else ""
