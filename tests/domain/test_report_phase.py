"""보고서의 중간·완료 구분 (ADR 0106 덧붙임) — 고른 값 → 제목 규칙 → 모름(묻기). 순수 함수 표."""

from __future__ import annotations

import pytest

from rra.domain.rules import report_phase as R


@pytest.mark.parametrize(
    ("content", "title", "want"),
    [
        (
            {"report_phase": "interim"},
            "연구완료 (중간) 보고서",
            ("interim", "chosen"),
        ),  # 고른 값이 먼저
        (
            {"report_phase": "final"},
            "2027 중간보고서",
            ("final", "chosen"),
        ),  # 제목과 달라도 고른 값
        ({}, "2027 중간보고서", ("interim", "title")),  # 고른 값 없는 기존 문서 — 제목 규칙
        ({}, "연구완료보고서", ("final", "title")),
        (None, "최종 보고서", ("final", "title")),
        ({}, "연구완료 (중간) 보고서", (None, "unknown")),  # 공식 서식 이름 — 둘 다 → 묻는다
        ({}, "보고서", (None, "unknown")),  # 둘 다 없음 → 묻는다
        ({"report_phase": "weird"}, "보고서", (None, "unknown")),  # 모르는 값은 고른 값이 아니다
    ],
)
def test_phase_of(content, title, want):
    assert R.phase_of(content, title) == want


def test_report_content_validates_keeps_and_clears():
    assert R.report_content("report", {"values": {}, "report_phase": "final"}) == {
        "values": {},
        "report_phase": "final",
    }
    # 보내지 않으면 지금 값을 둔다(내용을 통째로 보내는 경로)
    assert R.report_content("report", {"values": {"a": 1}}, {"report_phase": "interim"}) == {
        "values": {"a": 1},
        "report_phase": "interim",
    }
    assert R.report_content("report", {"values": {}}, {}) == {"values": {}}
    assert R.report_content("report", {"report_phase": None}, {"report_phase": "final"}) == {}
    with pytest.raises(R.ReportPhaseError, match="중간 보고서"):
        R.report_content("report", {"report_phase": "middle"})
    # 보고서가 아니면 그대로
    assert R.report_content("research_plan", {"report_phase": "x"}) == {"report_phase": "x"}


def test_report_field_length_cap():
    ok = {"values": {"goal": ["가" * 2500, "나" * 2500], "period": "다" * 5000}}
    assert R.report_content("report", ok) == ok
    for values in ({"goal": ["가" * 2500, "나" * 2501]}, {"period": "다" * 5001}):
        with pytest.raises(R.ReportPhaseError, match="5,000자"):
            R.report_content("report", {"values": values})
    # 보고서가 아니면 보지 않는다
    assert R.report_content("research_plan", {"values": {"x": "가" * 6000}})["values"]["x"]
