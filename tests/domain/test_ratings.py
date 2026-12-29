"""한 줄 평가 규칙·모델 (ADR 0131) — 바깥 연결 없음."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from rra.domain.models.rating import RatingAnswer, RatingsSettings, RatingTally
from rra.domain.rules import ratings as rules

CHOICES = [{"key": "good", "label": "예"}, {"key": "poor", "label": "아니오"}]


def cfg(**over) -> RatingsSettings:
    base = {"enabled": True, "choices": CHOICES, "kinds": ["proposal", "slides"], "max_hours": 100}
    return RatingsSettings.model_validate(base | over)


def fill(n: int, *, kind="proposal", month="2026-12", hours=None, totals=None):
    totals = totals or {}
    for _ in range(n):
        totals = rules.add(totals, month, kind, RatingAnswer("good", hours))
    return totals


def test_settings_reject_typos():
    for bad in (
        {"kinds": ["no_such_kind"]},
        {"kinds": ["slides", "slides"]},
        {"choices": CHOICES[:1]},
        {"choices": [CHOICES[0], CHOICES[0]]},
        {"min_shown": 4},  # 5건보다 적은 답을 보이게 할 수 없다
        {"typo": 1},
    ):
        with pytest.raises(ValidationError):
            cfg(**bad)
    assert RatingsSettings().enabled is False  # 설정 파일이 없으면 꺼짐


def test_may_ask_only_listed_kinds_and_never_admin():
    assert rules.may_ask(cfg(), "slides", is_admin=False)
    assert not rules.may_ask(cfg(), "slides", is_admin=True)
    assert not rules.may_ask(cfg(), "report", is_admin=False)


@pytest.mark.parametrize("hours,kept", [(None, None), (0.1, 0.1), (2.04, 2.0), (100, 100)])
def test_hours_accepted(hours, kept):
    assert rules.check_answer(cfg(), "good", hours) == RatingAnswer("good", kept)


@pytest.mark.parametrize("hours", [0, 0.04, -1, 100.1, float("nan"), float("inf")])
def test_hours_out_of_range(hours):
    with pytest.raises(rules.RatingRejected, match="0.1부터 100"):
        rules.check_answer(cfg(), "good", hours)


def test_skip_and_unknown_choice():
    assert rules.check_answer(cfg(), None, 3) is None
    with pytest.raises(rules.RatingRejected):
        rules.check_answer(cfg(), "fair", None)


def test_add_does_not_touch_the_old_totals():
    first = fill(1, hours=0.1)
    second = rules.add(first, "2026-12", "proposal", RatingAnswer("poor", 0.2))
    assert first["2026-12"]["proposal"] == RatingTally(
        counts={"good": 1}, hours_count=1, hours_sum=0.1
    )
    assert second["2026-12"]["proposal"] == RatingTally(
        counts={"good": 1, "poor": 1}, hours_count=2, hours_sum=0.3
    )


def test_summary_adds_months_and_hides_small_counts():
    totals = fill(2, month="2026-11", hours=4)
    totals = fill(2, totals=totals, hours=4)
    proposal, slides = rules.summarize(cfg(), totals)
    assert (proposal.counts, proposal.total, proposal.average_hours) == (None, None, None)
    assert slides.counts is None and slides.label == "보고회 발표자료"
    totals = fill(1, totals=totals)  # 다섯째 답 — 시간은 4건뿐
    proposal = rules.summarize(cfg(), totals)[0]
    assert proposal.counts == {"good": 5, "poor": 0} and proposal.total == 5
    assert proposal.average_hours is None
    proposal = rules.summarize(cfg(), fill(1, totals=totals, hours=9))[0]
    assert proposal.average_hours == 5.0
    assert rules.few_label(cfg()) == "5건 미만"


def test_summary_keeps_kinds_dropped_from_settings():
    rows = rules.summarize(cfg(kinds=["slides"]), fill(5))
    assert [(r.kind, r.total) for r in rows] == [("slides", None), ("proposal", 5)]


def test_mark_and_month():
    mark = rules.mark_of("doc", "d-aaaaaaaaaaaa")
    assert len(mark) == 64 and "aaaaaaaaaaaa" not in mark
    assert mark != rules.mark_of("run", "d-aaaaaaaaaaaa")
    assert rules.month_of(date(2026, 1, 31)) == "2026-01"
