"""과제 분야 짐작 (ADR 0122) — 강한 신호 먼저, 갈리지 않으면 짐작하지 않는다."""

from __future__ import annotations

from datetime import date

import pytest

from rra.composition import build_forms
from rra.domain.models.research_field import FIELD_LABELS, FieldMark
from rra.domain.models.selection import UTILIZATION
from rra.domain.rules.research_field import (
    MANAGEMENT_CHECKS,
    TECHNOLOGY_CHECKS,
    FieldSignals,
    guess_field,
    mark_applies,
)

M, T = "management", "technology"


@pytest.mark.parametrize(
    ("signals", "field"),
    [
        (FieldSignals(utilization=["regulation", "feasibility", "software"]), M),
        (FieldSignals(utilization=["facility_method"], task_type="basic"), T),
        # 체크가 비기면 다음 신호로
        (FieldSignals(utilization=["regulation", "software"], task_type="development"), T),
        (FieldSignals(utilization=["other", "manual"]), None),
        (FieldSignals(task_type="applied"), None),
        (FieldSignals(department="경영연구처"), M),
        (FieldSignals(department="기술연구처"), T),
        (FieldSignals(department="기술경영처"), None),
        # 앞의 신호가 뒤의 신호를 이긴다
        (FieldSignals(utilization=["regulation"], department="기술연구처", text="센서 레일"), M),
        (FieldSignals(text="요금 수요와 고객 만족도"), M),
        (FieldSignals(text="궤도 센서 영상 감지"), T),
        (FieldSignals(text="센서"), None),  # 한 낱말 차이로는 정하지 않는다
        (FieldSignals(text="요금 수요 센서 궤도"), None),
        (FieldSignals(), None),
    ],
)
def test_guess(signals, field):
    guess = guess_field(signals)
    assert (guess.field if guess else None) == field
    if guess:
        assert guess.why


def test_check_groups_are_real_and_disjoint():
    assert not MANAGEMENT_CHECKS & TECHNOLOGY_CHECKS
    assert set(UTILIZATION) >= MANAGEMENT_CHECKS | TECHNOLOGY_CHECKS


def test_field_keys_are_those_of_the_report_forms():
    forms = build_forms()
    for form in ("bylaw_annex06", "bylaw_annex07"):
        options = forms[form].section("field").options
        assert {o.key: o.label for o in options} == FIELD_LABELS


def test_mark_belongs_to_one_project():
    mark = FieldMark(
        project_id="p-1", project_created_at="t1", field=M, confirmed_on=date(2026, 12, 25)
    )
    assert mark_applies(mark, "p-1", "t1")
    assert not mark_applies(mark, "p-1", "t2")  # 지운 뒤 같은 id 로 새로 만든 과제
    assert not mark_applies(mark, "p-2", "t1")
    assert not mark_applies(None, "p-1", "t1")
