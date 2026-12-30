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
        ("2027-01-15", "2027-01-01", "2027-01-31", "2027년 1월호", 5),
        ("2026-12-10", "2026-12-01", "2026-12-31", "2026년 12월호", 5),
        ("2027-01-02", "2027-01-01", "2027-01-31", "2027년 1월호", 5),
        ("2027-05-31", "2027-05-01", "2027-05-31", "2027년 5월호", 6),
        ("2028-02-29", "2028-02-01", "2028-02-29", "2028년 2월호", 5),
        ("2027-02-10", "2027-02-01", "2027-02-28", "2027년 2월호", 4),
    ],
)
def test_a_month_is_the_calendar_month(day, start, end, label, weeks):
    month = p.period_of("monthly", date.fromisoformat(day))
    assert (month.start.isoformat(), month.end.isoformat()) == (start, end)
    assert p.label(month) == label
    assert len(p.weeks_of(month)) == weeks


def test_december_is_cut_into_weeks_at_its_ends():
    weeks = p.weeks_of(p.period_of("monthly", date(2026, 12, 31)))
    days = [(w.name, w.start.day, w.end.day) for w in weeks]
    assert days == [
        ("1주", 1, 6),
        ("2주", 7, 13),
        ("3주", 14, 20),
        ("4주", 21, 27),
        ("5주", 28, 31),
    ]
    # 두 달에 걸친 주의 주간호는 양쪽 달의 재료다
    january = p.weeks_of(p.period_of("monthly", date(2027, 1, 1)))
    assert weeks[-1].whole == january[0].whole and (january[0].start.day, january[0].end.day) == (
        1, 3)  # fmt: skip


def test_ten_years_have_no_gap_between_months_and_weeks():
    month = p.period_of("monthly", date(2026, 1, 15))
    for _ in range(120):
        weeks = p.weeks_of(month)
        assert weeks[0].start == month.start and weeks[-1].end == month.end
        assert 4 <= len(weeks) <= 6
        for a, b in zip(weeks, weeks[1:], strict=False):
            assert b.start == a.end + timedelta(days=1) and b.start.weekday() == 0
        for w in weeks:
            assert p.number_in_month(w.start) == p.number_in_month(w.end) == w.number
            assert w.whole.start <= w.start <= w.end <= w.whole.end
        for period in (month, *(w.whole for w in weeks)):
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
        ("2027-01-01", "weekly-20261221", "monthly-202612"),  # 마지막 주가 안 끝나도 달은 끝났다
        ("2026-12-31", "weekly-20261221", "monthly-202611"),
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
        ("monthly", "2027-01-04", "2027-01-31"),  # 목요일로 묶던 앞 규칙의 달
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

    assert p.within(at(2026, 12, 1), month) and p.within(at(2026, 12, 31), month)
    assert not p.within(at(2026, 11, 30), month) and not p.within(at(2027, 1, 1), month)
    december = at(2026, 12, 1, "month")  # 달까지만 알아도 그 달의 것이다. 주는 정하지 못한다
    week = p.period_of("weekly", date(2026, 12, 10))
    assert p.within(december, month) and not p.dated_well(december)
    assert not p.within(december, week) and p.may_be_within(december, week)
    assert not p.may_be_within(at(2026, 10, 1, "month"), month)
    assert not p.within(SourceDate(raw="2026"), month)
    assert p.date_label(december) == "2026. 12."


def test_a_month_may_be_made_on_its_last_day_only():
    last = date(2026, 12, 31)
    assert p.closing("monthly", last) == p.period_of("monthly", last)
    assert p.closing("monthly", date(2026, 12, 30)) is None and p.closing("weekly", last) is None
    assert p.closing("weekly", date(2027, 1, 31)) is None  # 일요일이어도 주간은 끝난 뒤에


@pytest.mark.parametrize(
    ("at", "said"),
    [
        ("2026-12-30T15:00:00+00:00", "12월 31일 오전 기준"),
        ("2026-12-31T02:59:00+00:00", "12월 31일 오전 기준"),
        ("2026-12-31T03:00:00+00:00", "12월 31일 오후 기준"),
    ],
)
def test_the_hour_is_told_in_korean_time(at, said):
    assert p.as_of_label(at) == said


def test_newest_issue_first():
    names = ["weekly-20270104", "monthly-202701", "weekly-20270125", "bad", "monthly-202612"]
    assert p.newest_first(names) == [
        "monthly-202701", "weekly-20270125", "weekly-20270104", "monthly-202612",
    ]  # fmt: skip
