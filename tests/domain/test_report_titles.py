"""AI 가 지은 제목은 자료로 확인되는 것만 (ADR 0137)."""

import time

import pytest

from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import FinalReportSettings, OutlineSettings
from rra.domain.models.final_report_work import (
    PlanAppendix,
    PlanChapter,
    PlanSection,
    ReportPlan,
)
from rra.domain.rules import citation_check, report_front, report_writing, source_outline
from rra.domain.rules.report_titles import grounded
from tests.tools.report_docs import doc

CFG = OutlineSettings()
DOCS = {
    "src1": doc(
        "1. 배수로 조사",
        "1.1 막힘의 원인",
        "막힘은 비 온 뒤에 늘었다. 47곳을 살폈다.",
        "부록",
        "점검표의 글이다.",
    )
}
UNITS = source_outline.all_units(DOCS, CFG)
BODY = next(u for u in UNITS if u.title == "막힘의 원인")


def plan(chapter: str, section: str, appendix: str = "점검표") -> ReportPlan:
    last = [u.id for u in UNITS if u.role == "appendix"] or [BODY.id]
    return ReportPlan(
        chapters=[
            PlanChapter(
                id="",
                title=chapter,
                role="body",
                sections=[PlanSection(id="", title=section, units=[BODY.id])],
            )
        ],
        appendices=[PlanAppendix(id="", title=appendix, units=last)],
    )


@pytest.mark.parametrize("title", ["막힘의 원인", "배수로 막힘", "비 온 뒤의 막힘", "47곳의 막힘"])
def test_titles_from_the_sources_stay(title):
    made = grounded(plan(title, title), UNITS, DOCS, CFG)
    assert made.chapters[0].title == made.chapters[0].sections[0].title == title


@pytest.mark.parametrize("title", ["52곳의 막힘", "한빛연구원의 막힘 조사", "막힘 30% 감소"])
def test_made_up_titles_become_the_title_of_the_source(title):
    made = grounded(plan(title, title), UNITS, DOCS, CFG)
    assert made.chapters[0].title == "배수로 조사"
    assert made.chapters[0].sections[0].title == "막힘의 원인"


def test_a_long_section_id_makes_a_valid_paragraph_id():
    name = report_writing.block_name("p-" + "s" * 40, 12)
    assert len(name) <= 36 and name != report_writing.block_name("p-" + "s" * 39 + "t", 12)
    assert report_writing.block_name("p-s1", 2) == "p-s1-2"


def test_a_long_blank_line_is_read_quickly():
    began = time.perf_counter()
    source = {"src1": doc("1. 앞", "○ " + " " * 40_000 + "끝", "가 나" + " " * 40_000 + "끝")}
    assert report_front.find(source, FinalReportSettings()) == []
    assert time.perf_counter() - began < 1


def test_rewritten_text_that_left_its_source_is_counted():
    def report(text: str, origin: str) -> FinalReport:
        ref = {"source": "src1", "block": "b0003"}
        block = {"kind": "paragraph", "id": "p1", "text": text, "refs": [ref], "origin": origin}
        section = {"id": "s1", "title": "절", "blocks": [block]}
        return FinalReport.model_validate(
            {"chapters": [{"id": "c1", "title": "장", "sections": [section]}]}
        )

    def found(text: str, origin: str = "user") -> int:
        got = citation_check.report_check(report(text, origin), DOCS, 25, 0.3)
        return len(got.mismatched)

    assert found("승강장 의자의 색깔을 새로 고르기로 하였다.") == 1
    assert found("비 온 뒤에 막힘이 늘었다.") == 0
    assert found("승강장 의자의 색깔을 새로 고르기로 하였다.", "ai") == 0
