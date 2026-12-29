"""한 줄 평가 규칙·모델 (ADR 0131) — 바깥 연결 없음."""

from __future__ import annotations

import random

import pytest
from pydantic import ValidationError

from rra.domain.models.rating import RatingAnswer, RatingBox, RatingsSettings, RatingTally
from rra.domain.rules import ratings as rules

CHOICES = [{"key": "good", "label": "예"}, {"key": "poor", "label": "아니오"}]


def cfg(**over) -> RatingsSettings:
    base = {"enabled": True, "choices": CHOICES, "kinds": ["proposal", "slides"], "max_hours": 100}
    return RatingsSettings.model_validate(base | over)


def fill(n: int, *, kind="proposal", hours=None, totals=None, batch=5):
    totals = totals or {}
    for _ in range(n):
        totals = rules.add(totals, kind, RatingAnswer("good", hours), batch=batch)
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
    second = rules.add(first, "proposal", RatingAnswer("poor", 0.2), batch=5)
    one = RatingTally(counts={"good": 1}, hours_count=1, hours_sum=0.1)
    assert first["proposal"] == RatingBox(waiting=one)
    two = RatingTally(counts={"good": 1, "poor": 1}, hours_count=2, hours_sum=0.3)
    assert second["proposal"] == RatingBox(waiting=two)


def test_shown_totals_move_in_batches():
    totals = fill(4, hours=4)
    row, slides = rules.summarize(cfg(), totals)
    assert (row.counts, row.total, row.average_hours) == (None, None, None)
    assert slides.counts is None and slides.label == "보고회 발표자료"
    totals = fill(1, totals=totals)  # 다섯째 답 — 시간은 4건뿐
    row = rules.summarize(cfg(), totals)[0]
    assert row.counts == {"good": 5, "poor": 0} and row.total == 5
    assert row.average_hours is None
    totals = fill(1, totals=totals, hours=9)  # 시간 답 다섯째 — 건수는 아직 그대로
    row = rules.summarize(cfg(), totals)[0]
    assert (row.total, row.average_hours) == (5, 5.0)
    assert rules.few_label(cfg()) == "5건 미만"
    assert "5건 모일 때마다" in rules.update_note(cfg())


@pytest.mark.parametrize("batch", [5, 8])
def test_two_looks_never_differ_by_a_few_answers(batch):
    """답을 하나씩 더하며 매번 보아도, 앞서 본 것과의 차이는 0 이거나 한 묶음 이상이다."""
    rng = random.Random(7)
    settings, totals = cfg(min_shown=batch), {}
    seen, seen_hours, given = {"good": 0, "poor": 0}, (0, 0.0), 0
    for _ in range(200):
        answer = RatingAnswer(rng.choice(["good", "poor"]), rng.choice([None, 1.5, 77]))
        given += 1
        totals = rules.add(totals, "proposal", answer, batch=batch)
        row = rules.summarize(settings, totals)[0]
        now = row.counts or {"good": 0, "poor": 0}
        moved = sum(abs(now[k] - seen[k]) for k in now)
        assert moved == 0 or moved >= batch
        shown = totals["proposal"].shown
        hours = (shown.hours_count, shown.hours_sum)
        assert hours == seen_hours or hours[0] - seen_hours[0] >= batch
        if row.average_hours is not None:
            assert row.average_hours == round(hours[1] / hours[0], 1)
        seen, seen_hours = now, hours
        assert given - sum(seen.values()) < batch  # 잃는 답 없이 다음 묶음에 들어간다


def test_batch_is_never_smaller_than_five():
    assert fill(4, batch=1)["proposal"].shown == RatingTally()


def test_summary_keeps_kinds_dropped_from_settings():
    rows = rules.summarize(cfg(kinds=["slides"]), fill(5))
    assert [(r.kind, r.total) for r in rows] == [("slides", None), ("proposal", 5)]


def test_mark_needs_the_secret():
    mark = rules.mark_of(b"k" * 32, "doc", "d-aaaaaaaaaaaa")
    assert len(mark) == 64 and "aaaaaaaaaaaa" not in mark
    assert mark == rules.mark_of(b"k" * 32, "doc", "d-aaaaaaaaaaaa")
    assert mark != rules.mark_of(b"x" * 32, "doc", "d-aaaaaaaaaaaa")
    assert mark != rules.mark_of(b"k" * 32, "run", "d-aaaaaaaaaaaa")
