"""연구 칸의 자료원 — OpenAlex·ScienceON·NTIS·KIPRIS 에서 검색어로 찾는다 (ADR 0152).

쓰는 길은 이미 있는 어댑터의 것이다: 호출 간격·하루 호출 수·키·허용 주소가 그대로 걸린다. 답을
서지(`Study`)로 옮기는 것은 순수 함수이고, 자료원이 준 값만 적는다. 저자·발명자·연구책임자의 이름은
읽지 않는다 — 기관 이름만 남기고, 출원인이 개인이면 "개인" 으로 적는다.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from rra.adapters.sources._orgs import is_organization
from rra.adapters.sources.kipris import normalize_patent
from rra.adapters.sources.ntis.projects import normalize_project
from rra.adapters.sources.openalex import normalize_work
from rra.adapters.sources.periodical._source import reason_of
from rra.adapters.sources.periodical._text import source_date
from rra.adapters.sources.periodical.kipris import KiprisPeriodSource
from rra.adapters.sources.periodical.openalex import (
    API as OPENALEX_API,
)
from rra.adapters.sources.periodical.openalex import (
    OpenAlexPeriodSource,
    search_expr,
    without_notice,
)
from rra.adapters.sources.scienceon.normalize import normalize_record
from rra.domain.models.periodical import SourceDate, Study
from rra.domain.models.periodical_studies import FoundStudy, Span, StudyFind, StudyQuery
from rra.domain.rules.source_ip import SourceIpBlocked

logger = logging.getLogger("rra.sources.periodical")

SELECT = (
    "id,doi,display_name,publication_date,publication_date_precision,abstract_inverted_index,"
    "primary_location,type,language,authorships,biblio"
)
PERSON = "개인"
TEXT_CHARS = 8000
_EFFECT = re.compile(r"\[기대효과\].*$", re.DOTALL)
_REGISTERED = re.compile(r"(\d{2})(\d{7})(?:0000)?")
_OPENED = re.compile(r"(\d{2})(\d{4})(\d{7})")


# ── 서지로 옮기기 (순수 함수) ─────────────────────────────
def _issue(volume: str, number: str, pages: str) -> str:
    head = f"{volume}({number})" if volume and number else volume
    return ", ".join(p for p in (head, pages) if p)[:60]


def _pages(first: Any, last: Any) -> str:
    a, b = str(first or "").strip(), str(last or "").strip()
    return f"{a}-{b}" if a and b and a != b else a


def openalex_study(work: Mapping[str, Any], side: str) -> FoundStudy | None:
    try:
        doc = normalize_work({**work, "authorships": []})
    except ValueError:
        return None
    raw = str(work.get("publication_date") or "")
    sure, day = work.get("publication_date_precision"), source_date(raw)
    if day.value is None or sure not in ("day", "month", "year"):
        day = SourceDate(raw=raw[:60])
    else:
        day = day.model_copy(update={"precision": sure})
    url = f"https://doi.org/{doc.doi}" if doc.doi else str(work.get("id") or "")
    b = work.get("biblio") if isinstance(work.get("biblio"), dict) else {}
    issue = _issue(
        str(b.get("volume") or "").strip(),
        str(b.get("issue") or "").strip(),
        _pages(b.get("first_page"), b.get("last_page")),
    )
    return FoundStudy(
        source="openalex",
        title=doc.title,
        outlet=str(doc.raw.get("venue") or "")[:300],
        published=day,
        url=url,
        text=without_notice(doc.abstract or "")[:TEXT_CHARS],
        study=Study(kind="paper", side=side, number=url, org=_first_org(work), issue=issue),
    )


def _first_org(work: Mapping[str, Any]) -> str:
    """첫 저자의 소속 기관 — 저자의 이름은 보지 않는다."""
    rows = work.get("authorships")
    for a in rows if isinstance(rows, list) else []:
        for x in (a.get("institutions") if isinstance(a, dict) else None) or []:
            if isinstance(x, dict) and (name := str(x.get("display_name") or "").strip()):
                return name[:100]
    return ""


def scienceon_study(raw: Mapping[str, Any]) -> FoundStudy | None:
    """국내 논문. 달이나 날이 00 인 날짜는 아는 데까지만 적는다."""
    try:
        doc = normalize_record(raw)
    except ValueError:
        return None
    url = f"https://doi.org/{doc.doi}" if doc.doi else (doc.url or "")
    pages = re.sub(r"^pp?\.\s*", "", str(raw.get("PageInfo") or "").strip())
    journal = str(doc.raw.get("journal") or "")
    where = [n for n in str(raw.get("Affiliation") or "").split(";") if is_organization(n)]
    return FoundStudy(
        source="scienceon",
        title=doc.title,
        outlet=re.split(r"\s=\s", journal)[0].strip(),
        published=source_date(str(raw.get("Pubdate") or raw.get("Pubyear") or "")),
        url=url,
        text=(doc.abstract or "")[:TEXT_CHARS],
        study=Study(
            kind="paper",
            side="home",
            number=url or str(doc.raw["cn"]),
            org=_whole(where[0]) if where else "",
            issue=_issue(
                str(raw.get("VolNo1") or "").strip(), str(raw.get("VolNo2") or "").strip(), pages
            ),
        ),
    )


def _whole(name: str) -> str:
    """ "가상대학교 철도학과" → "가상대학교"."""
    first = name.split()[0]
    return (first if first.endswith("대학교") else name.strip())[:100]


def ntis_study(raw: Mapping[str, Any]) -> FoundStudy | None:
    """국가 과제. 기대효과는 한 일이 아니므로 글에 담지 않는다."""
    try:
        doc = normalize_project(raw, ())
    except ValueError:
        return None
    if doc.project_period is None:
        return None
    started, ended = doc.project_period
    number, orgs = str(doc.raw["project_no"]), doc.raw["agencies"]
    return FoundStudy(
        source="ntis",
        title=doc.title,
        outlet="NTIS",
        published=SourceDate(raw=started.isoformat(), value=started, precision="day"),
        url=f"https://www.ntis.go.kr/project/pjtInfo.do?pjtId={number}",
        text=_EFFECT.sub("", doc.abstract or "").strip()[:TEXT_CHARS],
        study=Study(
            kind="project",
            side="home",
            number=number,
            org=str(orgs[0])[:100] if orgs else "",
            started=started,
            ended=ended,
        ),
    )


def _iso(value: Any) -> date | None:
    return date.fromisoformat(value) if value else None


def kipris_study(rec: Mapping[str, str], until: date) -> FoundStudy | None:
    """국내 특허. 등록번호와 등록일이 함께 있고 그날이 지났을 때만 등록 특허다. 공고일은 등록일로
    쓰지 않는다."""
    try:
        doc = normalize_patent(rec, ())
    except ValueError:
        return None
    r = doc.raw
    opened, registered = _iso(r["opening_date"]), _iso(r["registration_date"])
    no = _REGISTERED.fullmatch(str(r["registration_no"] or ""))
    seen = _OPENED.fullmatch(re.sub(r"\D", "", str(rec.get("openNumber") or "")))
    if registered and no and registered <= until:
        status, number, day = "registered", f"{no[1]}-{no[2]}", registered
    elif opened and seen and opened <= until:
        status, number, day = "opened", "-".join(seen.groups()), opened
    else:
        return None
    owners = r["applicants"]
    return FoundStudy(
        source="kipris",
        title=doc.title,
        outlet="등록특허공보" if status == "registered" else "공개특허공보",
        published=SourceDate(raw=day.isoformat(), value=day, precision="day"),
        url=f"https://doi.org/10.8080/{doc.application_no}",
        text=(doc.abstract or "")[:TEXT_CHARS],
        study=Study(
            kind="patent",
            side="home",
            number=number,
            org=str(owners[0])[:100] if owners else PERSON,
            status=status,
            opened=opened,
            registered=registered,
            announced=_iso(r["public_date"]),
        ),
    )


# ── 찾기 ──────────────────────────────────────────────────
class _StudySource:
    """까닭을 나눠 알리고, 받은 데까지는 준다. 답을 파일에 남기지 않는다."""

    id: str
    label: str

    def __init__(self, *, most: int = 40):
        self.most = most

    def __repr__(self) -> str:
        return f"{type(self).__name__}()"

    async def find(self, query: StudyQuery, span: Span) -> StudyFind:
        rows: list[FoundStudy] = []
        try:
            await self._collect(query, span, rows)
        except Exception as exc:  # 취소는 그대로 올라간다
            why = "refused" if isinstance(exc, SourceIpBlocked) else reason_of(exc)
            logger.warning(
                "periodical.study_failed source=%s why=%s err=%s", self.id, why, type(exc).__name__
            )
            return StudyFind(rows=rows, failed=why)
        return StudyFind(rows=rows)

    async def _collect(self, query: StudyQuery, span: Span, rows: list[FoundStudy]) -> None:
        raise NotImplementedError

    @staticmethod
    def _add(rows: list[FoundStudy], found: Iterable[FoundStudy | None], most: int) -> None:
        have = {(r.study.kind, r.study.number) for r in rows}
        for f in found:
            if f is not None and len(rows) < most and (f.study.kind, f.study.number) not in have:
                have.add((f.study.kind, f.study.number))
                rows.append(f)


class OpenAlexStudies(_StudySource):
    """해외 논문(한국 기관의 저자가 없는 것)과 국내 기관의 영어 논문. 기간과 초록이 있는 것만,
    관련도 차례로."""

    id = "openalex"
    label = "OpenAlex"

    def __init__(self, api: OpenAlexPeriodSource, **kw):
        super().__init__(**kw)
        self.api = api

    async def _collect(self, query, span, rows) -> None:
        if not query.en:
            return
        said = search_expr(tuple(query.en))
        if said == "()":
            return
        if self.api.options.rail_words:
            said = f"{said} AND {search_expr(self.api.options.rail_words)}"
        for side, since, country in (("world", span.world, "!kr"), ("home", span.home, "kr")):
            filters = [
                f"from_publication_date:{since.isoformat()}",
                f"to_publication_date:{span.until.isoformat()}",
                "type:article",
                "is_retracted:false",
                "has_abstract:true",
                f"authorships.institutions.country_code:{country}",
                f"title_and_abstract.search:{said}",
            ]
            data = await self.api.ask(
                OPENALEX_API,
                {
                    "filter": ",".join(filters),
                    "select": SELECT,
                    "per-page": self.most,
                    "sort": "relevance_score:desc",
                },
            )
            works = data.get("results")
            if not isinstance(works, list):
                raise ValueError("results")
            found = [openalex_study(w, side) for w in works if isinstance(w, dict)]
            self._add(rows, found, len(rows) + self.most)


class ScienceOnStudies(_StudySource):
    """국내 논문. 자료원이 기간을 가르지 못해 받은 뒤 규칙이 거른다. 해만 아는 논문은 1월 1일로
    적히므로 그 해의 첫날부터 남긴다."""

    id = "scienceon"
    label = "ScienceON"

    def __init__(self, inner: Any, **kw):
        super().__init__(**kw)
        self.inner = inner  # ScienceOnSource — 국내 논문만 찾게 만든 것

    async def _collect(self, query, span, rows) -> None:
        for q in query.ko:
            raws = await self.inner.search(q, self.most)
            fresh = [
                f
                for f in map(scienceon_study, raws)
                if f and f.published.value and f.published.value >= date(span.home.year, 1, 1)
            ]
            self._add(rows, fresh, self.most)


class NtisStudies(_StudySource):
    """국가 과제. 여러 해의 과제는 해마다 번호가 달라 새것부터 싣는다."""

    id = "ntis"
    label = "NTIS"

    def __init__(self, inner: Any, **kw):
        super().__init__(**kw)
        self.inner = inner  # NtisProjectSource

    async def _collect(self, query, span, rows) -> None:
        if not span.projects:
            return
        for q in query.ko:
            found = [f for f in map(ntis_study, await self.inner.search(q, self.most)) if f]
            started = [f for f in found if f.study.started <= span.until]
            started.sort(key=lambda f: f.study.ended or date.max, reverse=True)
            self._add(rows, started, self.most * len(query.ko))


class KiprisStudies(_StudySource):
    """국내 특허 — 등록일이나 공개일이 기간 안인 것."""

    id = "kipris"
    label = "KIPRIS"

    def __init__(self, api: KiprisPeriodSource, **kw):
        super().__init__(**kw)
        self.api = api

    async def _collect(self, query, span, rows) -> None:
        when = f"{span.home:%Y%m%d}~{span.until:%Y%m%d}"
        for q in query.ko:
            for cell in ("registerDate", "openDate"):
                recs, _total = await self.api.ask(
                    {
                        "word": q,
                        cell: when,
                        "patent": "true",
                        "utility": "true",
                        "numOfRows": self.most,
                        "pageNo": 1,
                    }
                )
                found = (kipris_study(r, span.until) for r in recs)
                self._add(rows, found, self.most * len(query.ko))


class NoKeyStudies(_StudySource):
    """키가 없어 묻지 못하는 자료원 — "없음"과 "확인하지 못함"을 나눈다."""

    def __init__(self, source_id: str, label: str):
        super().__init__()
        self.id, self.label = source_id, label

    async def find(self, query: StudyQuery, span: Span) -> StudyFind:
        return StudyFind(failed="no_key")
