"""정기 보고서의 기간과 이름 — 연말연시와 달의 경계 (ADR 0147)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from rra.domain.models.periodical import Period, SourceDate
from rra.domain.rules import periodical_period as p


@pytest.mark.parametrize(
    ("day", "start", "end", "label", "shown"),
    [
        ("2027-01-04", "2027-01-04", "2027-01-10", "2027년 1월 1주", "2027. 1. 4. ~ 1. 10."),
        ("2027-01-01", "2026-12-28", "2027-01-03", "2026년 12월 5주",
         "2026. 12. 28. ~ 2027. 1. 3."),
        ("2026-12-27", "2026-12-21", "2026-12-27", "2026년 12월 4주", "2026. 12. 21. ~ 12. 27."),
        # 목요일(4월 1일)이 다음 달이면 다음 달의 1주
        ("2027-03-30", "2027-03-29", "2027-04-04", "2027년 4월 1주", "2027. 3. 29. ~ 4. 4."),
        ("2028-02-29", "2028-02-28", "2028-03-05", "2028년 3월 1주", "2028. 2. 28. ~ 3. 5."),
    ],
)  # fmt: skip
def test_weeks_belong_to_the_month_of_their_thursday(day, start, end, label, shown):
    week = p.period_of("weekly", date.fromisoformat(day))
    assert (week.start.isoformat(), week.end.isoformat()) == (start, end)
    assert (p.label(week), p.range_label(week)) == (label, shown)


@pytest.mark.parametrize(
    ("day", "start", "end", "label", "weeks"),
    [
        ("2027-01-15", "2027-01-04", "2027-01-31", "2027년 1월호", 4),
        ("2026-12-10", "2026-11-30", "2027-01-03", "2026년 12월호", 5),
        ("2027-01-02", "2026-11-30", "2027-01-03", "2026년 12월호", 5),
        ("2027-04-10", "2027-03-29", "2027-05-02", "2027년 4월호", 5),
        ("2027-02-10", "2027-02-01", "2027-02-28", "2027년 2월호", 4),
    ],
)
def test_months_are_their_weeks_put_together(day, start, end, label, weeks):
    month = p.period_of("monthly", date.fromisoformat(day))
    assert (month.start.isoformat(), month.end.isoformat()) == (start, end)
    assert p.label(month) == label
    assert len(p.weeks_of(month)) == weeks


def test_ten_years_have_no_gap_and_every_week_is_in_one_month():
    month = p.period_of("monthly", date(2026, 1, 15))
    for _ in range(120):
        weeks = p.weeks_of(month)
        assert weeks[0].start == month.start and weeks[-1].end == month.end
        assert {p.month_of(w) for w in weeks} == {p.month_of(month)}
        assert [p.week_of_month(w) for w in weeks] == list(range(1, len(weeks) + 1))
        for period in (month, *weeks):
            assert p.period_of_id(p.issue_id(period)) == period
        following = p.period_of("monthly", month.end + timedelta(days=1))
        assert following.start == month.end + timedelta(days=1)
        assert p.previous(following) == month
        month = following


@pytest.mark.parametrize(
    ("today", "weekly", "monthly"),
    [
        ("2027-01-11", "weekly-20270104", "monthly-202612"),
        ("2027-01-04", "weekly-20261228", "monthly-202612"),
        ("2027-01-03", "weekly-20261221", "monthly-202611"),  # 12월의 마지막 주가 아직 안 끝났다
        ("2027-02-01", "weekly-20270125", "monthly-202701"),
    ],
)
def test_default_is_the_last_ended_period(today, weekly, monthly):
    today = date.fromisoformat(today)
    for kind, name in (("weekly", weekly), ("monthly", monthly)):
        period = p.default_period(kind, today)
        assert p.issue_id(period) == name
        assert p.ended(period, today) and not p.ended(p.period_of(kind, today), today)
        assert p.recent(kind, today, 3)[0] == period


@pytest.mark.parametrize(
    ("kind", "start", "end"),
    [
        ("weekly", "2027-01-05", "2027-01-11"),
        ("weekly", "2027-01-04", "2027-01-17"),
        ("monthly", "2027-01-01", "2027-01-31"),
        ("monthly", "2026-11-30", "2026-12-27"),
        ("monthly", "2026-12-07", "2027-01-03"),
    ],
)
def test_other_ranges_are_not_periods(kind, start, end):
    with pytest.raises(ValidationError):
        Period(kind=kind, start=date.fromisoformat(start), end=date.fromisoformat(end))


@pytest.mark.parametrize(
    "name", ["weekly-20270105", "weekly-20271399", "monthly-202713", "monthly-20270101", "x", ""]
)
def test_ids_that_name_no_period(name):
    assert p.period_of_id(name) is None


def test_only_known_days_are_within():
    month = p.period_of("monthly", date(2026, 12, 10))

    def at(y, m, d, precision="day"):
        return SourceDate(value=date(y, m, d), precision=precision)

    assert p.within(at(2026, 11, 30), month) and p.within(at(2027, 1, 3), month)
    assert not p.within(at(2026, 11, 29), month) and not p.within(at(2027, 1, 4), month)
    december = at(2026, 12, 1, "month")
    assert not p.within(december, month) and p.may_be_within(december, month)
    assert not p.may_be_within(at(2026, 10, 1, "month"), month)
    assert not p.within(SourceDate(raw="2026"), month)
    assert p.date_label(december) == "2026. 12."


def test_newest_issue_first():
    names = ["weekly-20270104", "monthly-202701", "weekly-20270125", "bad", "monthly-202612"]
    assert p.newest_first(names) == [
        "monthly-202701", "weekly-20270125", "weekly-20270104", "monthly-202612",
    ]  # fmt: skip
