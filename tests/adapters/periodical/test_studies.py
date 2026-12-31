"""연구 칸의 자료원 (ADR 0152) — 저장된 답과 가짜 누리집으로. 바깥을 부르지 않는다."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
import pytest

from rra.adapters.fake.periodical_studies import FakeStudySource
from rra.adapters.sources import _xml
from rra.adapters.sources._base import RateLimited
from rra.adapters.sources.periodical import studies as s
from rra.application.ports.periodical_studies import StudySourcePort
from rra.domain.models.periodical_studies import Span, StudyQuery
from rra.domain.rules.source_ip import SourceIpBlocked
from tests.periodical_sites import Site, make

ROOT = Path(__file__).resolve().parents[2] / "fixtures"
SPAN = Span(world=date(2026, 6, 30), home=date(2025, 12, 31), until=date(2026, 12, 31))
QUERY = StudyQuery(topic="점검", ko=["궤도 점검", "침목"], en=["track inspection", "a,b|c"])


def records(name: str, tag: str) -> list[dict[str, str]]:
    root = _xml.parse((ROOT / name).read_bytes())
    return [_xml.flatten(r) for r in _xml.find_records(root, tag)]


def test_a_korean_paper_keeps_the_record_and_no_person():
    raw = {"target": "ARTI", **records("scienceon/scienceon_ARTI_20261027_1.xml", "record")[1]}
    got = s.scienceon_study({**raw, "Author": "지어낸이름"})
    assert (got.study.kind, got.study.side) == ("paper", "home")
    assert got.study.number == got.url == "https://doi.org/10.11112/jksmi.2016.20.2.110"
    assert got.study.issue == "20(2), 110-121" and got.study.org == "한국철도기술연구원"
    assert " = " not in got.outlet and got.text and "지어낸이름" not in got.model_dump_json()
    # 달까지만 아는 날짜와, 학과까지 적힌 소속
    other = s.scienceon_study({**raw, "Pubdate": "20260400", "Affiliation": "가상대학교 철도학과"})
    assert other.published.precision == "month" and other.study.org == "가상대학교"
    assert s.scienceon_study({"target": "ARTI"}) is None


def test_a_national_project_tells_its_period_and_not_its_hopes():
    raw = records("ntis/ntis_project_20261027_track.xml", "HIT")[0]
    got = s.ntis_study(raw)
    assert (got.study.started, got.study.ended) == (date(2013, 12, 27), date(2018, 6, 26))
    assert got.study.org == "한국철도기술연구원" and got.study.number == raw["ProjectNumber"]
    assert "[연구목표]" in got.text and "[기대효과]" not in got.text
    assert raw["Manager/Name"] not in got.model_dump_json()


def test_a_patent_is_registered_only_with_its_own_day():
    rows = records("kipris/advanced/kipris_ipc_20261110_0.xml", "item")
    raw = next(r for r in rows if r.get("registerDate"))
    got = s.kipris_study(raw, SPAN.until)
    assert got.study.status == "registered" and got.study.number.startswith("10-")
    assert got.published.value == got.study.registered != got.study.announced
    # 등록일이 아직 오지 않았거나 없으면 공개 특허다 — 공고일을 등록일로 쓰지 않는다
    early = s.kipris_study(raw, date(2020, 6, 1))
    assert early.study.status == "opened" and early.published.value == early.study.opened
    none = {k: v for k, v in raw.items() if k not in ("registerDate", "openDate")}
    assert s.kipris_study(none, SPAN.until) is None
    assert s.kipris_study({**raw, "applicantName": "김지어"}, SPAN.until).study.org == "개인"


def work(**update) -> dict:
    found = json.loads((ROOT / "openalex/works_page1.json").read_text("utf-8"))["results"][0]
    biblio = {"volume": "9", "issue": "10", "first_page": "199", "last_page": "199"}
    return {**found, "publication_date_precision": "day", "biblio": biblio, **update}


def test_a_paper_abroad_has_its_institute_and_issue():
    got = s.openalex_study(work(), "world")
    assert got.study.org == "University of Birmingham" and got.study.issue == "9(10), 199"
    assert got.published.precision == "day"
    assert "Weston" not in got.model_dump_json()  # 저자의 이름은 읽지 않는다
    unsure = s.openalex_study(work(publication_date_precision=None), "world")
    assert unsure.published.value is None


async def test_openalex_asks_for_the_time_and_both_sides():
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params["filter"])
        return httpx.Response(200, json={"meta": {"count": 1}, "results": [work()]})

    api = make("openalex", Site(change=answer), options={"rail_words": ["rail", "metro"]})
    got = await s.OpenAlexStudies(api, most=5).find(QUERY, SPAN)
    assert got.failed is None and len(got.rows) == 1  # 같은 논문은 한 번만
    world, home = asked
    assert "from_publication_date:2026-06-30" in world and "country_code:!kr" in world
    assert "from_publication_date:2025-12-31" in home and "country_code:kr" in home
    # 거르기 문법에 쓰이는 글자가 든 낱말은 보내지 않는다
    said = 'title_and_abstract.search:("track inspection") AND ("rail" OR "metro")'
    assert world.endswith(said) and "has_abstract:true" in world
    none = await s.OpenAlexStudies(api).find(StudyQuery(ko=["점검"]), SPAN)
    assert none.rows == [] and len(asked) == 2


async def test_kipris_asks_by_day_and_counts_with_the_other_searches():
    site = Site()
    api = make("kipris", site)
    got = await s.KiprisStudies(api, most=5).find(QUERY, SPAN)
    assert got.failed is None
    asked = [dict(u.params) for u in site.urls]
    assert [(a["word"], "registerDate" in a) for a in asked] == [
        ("궤도 점검", True), ("궤도 점검", False), ("침목", True), ("침목", False),
    ]  # fmt: skip
    assert asked[0]["registerDate"] == "20251231~20261231"


class Inner:
    def __init__(self, rows=(), error=None):
        self.rows, self.error, self.asked = list(rows), error, []

    async def search(self, query, limit):
        self.asked.append(query)
        if self.error:
            raise self.error
        return self.rows


async def test_old_papers_and_projects_yet_to_start_are_left_out():
    raw = {"target": "ARTI", **records("scienceon/scienceon_ARTI_20261027_1.xml", "record")[0]}
    inner = Inner([raw, {**raw, "CN": "X1", "DOI": "", "Pubdate": "20260301"}])
    got = await s.ScienceOnStudies(inner).find(QUERY, SPAN)
    assert [r.published.raw for r in got.rows] == ["20260301"] and inner.asked == QUERY.ko
    weekly = SPAN.model_copy(update={"projects": False})
    assert (await s.NtisStudies(Inner(error=AssertionError())).find(QUERY, weekly)).rows == []


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (SourceIpBlocked("x"), "refused"),
        (RateLimited("x"), "quota"),
        (ValueError("x"), "bad_answer"),
    ],
)
async def test_a_failure_tells_why_and_does_not_raise(error, why):
    got = await s.NtisStudies(Inner(error=error)).find(QUERY, SPAN)
    assert (got.rows, got.failed) == ([], why)


async def test_every_study_source_keeps_the_port():
    """진짜와 가짜가 같은 약속을 지킨다 — 예외 없이, 날짜가 있는 연구나 까닭을 준다."""
    made = [
        s.OpenAlexStudies(make("openalex", Site(empty=True))),
        s.KiprisStudies(make("kipris", Site(status=500))),
        s.ScienceOnStudies(Inner()),
        s.NtisStudies(Inner(records("ntis/ntis_project_20261027_track.xml", "HIT"))),
        s.NoKeyStudies("ntis", "NTIS"),
        FakeStudySource(),
    ]
    for source in made:
        assert isinstance(source, StudySourcePort) and source.id and source.label
        got = await source.find(QUERY, SPAN)
        assert isinstance(got.rows, list)
        assert all(r.study.number and r.title for r in got.rows)
    assert (await made[4].find(QUERY, SPAN)).failed == "no_key"
