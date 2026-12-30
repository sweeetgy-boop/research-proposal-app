"""예약 실행의 차례 — 언제 무엇을 한 번만 하는가."""

from datetime import UTC, date, datetime, timedelta

import pytest

from rra.domain.models.periodical import LaneResult, ScheduledTry, SourceFailure
from rra.domain.models.periodical_settings import ScheduleSettings, ScheduleSlot
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_schedule as rules
from tests.periodicals import settings

KST = rules.KST


def cfg(weekly=True, monthly=True, **update):
    schedule = ScheduleSettings(
        weekly=ScheduleSlot(enabled=weekly, weekday="mon", at="05:30"),
        monthly=ScheduleSlot(enabled=monthly, weekday="wed", at="05:30"),
        **update,
    )
    return settings(schedule=schedule)


def at(y, m, d, hour=5, minute=30, second=0):
    return datetime(y, m, d, hour, minute, second, tzinfo=KST)


def due(now, c=None, tried=()):
    found = rules.due(c or cfg(), now, [ScheduledTry(issue=i, result="made") for i in tried])
    return [t.issue for t in found]


def weekly(y, m, d):
    return periods.issue_id(periods.period_of("weekly", date(y, m, d)))


@pytest.mark.parametrize(
    ("kind", "day", "turn"),
    [
        ("weekly", date(2027, 1, 5), at(2027, 1, 11)),
        ("weekly", date(2026, 12, 30), at(2027, 1, 4)),  # 해를 넘는 주
        ("monthly", date(2026, 12, 15), at(2027, 1, 6)),  # 12월호 — 다섯 주, 1월 3일에 끝난다
        ("monthly", date(2027, 1, 15), at(2027, 2, 3)),  # 네 주
        ("monthly", date(2027, 2, 15), at(2027, 3, 3)),
        ("monthly", date(2027, 4, 15), at(2027, 5, 5)),  # 다섯 주
    ],
)
def test_when_each_period_gets_its_turn(kind, day, turn):
    assert rules.turn_of(periods.period_of(kind, day), cfg()).at == turn


def test_a_turn_starts_at_half_past_five_and_not_a_minute_earlier():
    last, before = weekly(2027, 1, 5), weekly(2026, 12, 29)
    assert due(at(2027, 1, 11, 5, 29), cfg(monthly=False)) == []
    # 늦게라도 하는 날수를 늘리면 05:29 에는 아직 그 앞의 차례가 최근 것이다
    longer = cfg(monthly=False, catch_up_days=7)
    assert due(at(2027, 1, 11, 5, 29), longer) == [before]
    assert due(at(2027, 1, 11), longer) == [last]
    assert due(at(2027, 1, 11, 5, 29, 45), longer) == [last]  # launchd 가 조금 일찍 불렀다


def test_a_turn_is_done_once_whatever_came_of_it():
    now = at(2027, 1, 11)
    for result in ("running", "failed", "existed", "no_items", "made"):
        tries = [ScheduledTry(issue=weekly(2027, 1, 5), result=result)]
        assert rules.due(cfg(monthly=False), now, tries) == []


def test_only_the_latest_missed_turn_is_caught_up():
    """세 주를 꺼 두었다가 켜도 하나만."""
    assert due(at(2027, 2, 17, 9), cfg(monthly=False)) == [weekly(2027, 2, 10)]


def test_a_turn_missed_for_too_long_is_not_done():
    c = cfg(weekly=False)
    assert due(at(2027, 2, 3), c) == ["monthly-202701"]
    assert due(at(2027, 2, 9, 5, 30), c) == ["monthly-202701"]
    assert due(at(2027, 2, 9, 5, 31), c) == []


def test_weekly_goes_before_monthly_and_each_has_its_own_switch():
    now = at(2027, 2, 3)
    assert due(now) == [weekly(2027, 1, 27), "monthly-202701"]
    assert due(now, cfg(monthly=False)) == [weekly(2027, 1, 27)]
    assert due(now, cfg(weekly=False)) == ["monthly-202701"]
    off = cfg()
    off = off.model_copy(update={"monthly": off.monthly.model_copy(update={"enabled": False})})
    assert due(now, off) == [weekly(2027, 1, 27)]
    assert due(now, cfg().model_copy(update={"enabled": False})) == []


def test_turns_before_the_first_day_are_never_done():
    c = cfg(starts_on=date(2027, 1, 11))
    assert due(at(2027, 1, 7), c) == []
    assert due(at(2027, 1, 11), c) == [weekly(2027, 1, 5)]


def test_the_server_time_zone_does_not_matter():
    assert due(datetime(2027, 1, 10, 20, 30, tzinfo=UTC)) == due(at(2027, 1, 11))
    assert weekly(2027, 1, 5) in due(datetime(2027, 1, 10, 20, 30, tzinfo=UTC))


def test_every_turn_of_a_year_is_done_once_by_the_launchd_calls():
    c, tries, done = cfg(starts_on=date(2027, 1, 11)), [], []
    now = at(2027, 1, 1)
    while now < at(2028, 1, 1):
        if now.weekday() in (0, 2):
            for turn in rules.due(c, now, tries):
                tries.append(ScheduledTry(issue=turn.issue))
                done.append((turn.issue, now))
        now += timedelta(days=1)
    assert all(now.weekday() == (0 if i.startswith("weekly") else 2) for i, now in done)
    assert sum(i.startswith("weekly") for i, _ in done) == 51
    assert [i for i, _ in done if i.startswith("monthly")] == [
        f"monthly-2027{m:02}" for m in range(1, 12)
    ]


@pytest.mark.parametrize(
    ("now", "week", "month"),
    [
        (at(2026, 12, 31), at(2027, 1, 11), at(2027, 2, 3)),
        (at(2027, 1, 11, 5, 29), at(2027, 1, 11), at(2027, 2, 3)),
        (at(2027, 1, 11), at(2027, 1, 18), at(2027, 2, 3)),
        (at(2027, 2, 3), at(2027, 2, 8), at(2027, 3, 3)),
    ],
)
def test_the_next_time_shown(now, week, month):
    c = cfg(starts_on=date(2027, 1, 11))
    assert rules.upcoming("weekly", c, now) == week
    assert rules.upcoming("monthly", c, now) == month
    assert rules.upcoming("weekly", cfg(weekly=False), now) is None


def test_no_answer_from_any_source_is_not_the_same_as_no_news():
    down = SourceFailure(source="a", reason="connection")
    quiet = LaneResult(lane="news", asked=["a", "b"], failed=[down])
    assert rules.nothing_found([quiet]) == "no_items"
    assert rules.nothing_found([LaneResult(lane="news", asked=["a"], failed=[down])]) == "failed"
    assert rules.nothing_found([]) == "no_items"


def test_every_result_has_a_label_and_only_three_letters_go_out():
    from typing import get_args

    from rra.domain.models.periodical import TryResult

    assert set(rules.RESULT_LABELS) == set(get_args(TryResult))
    told = {r: rules.letter(r) for r in get_args(TryResult)}
    assert {r for r, x in told.items() if x is None} == {"running", "existed", "taken"}
    assert len({x for x in told.values() if x}) == 3
