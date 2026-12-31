"""예약 실행의 차례 — 언제 무엇을 한 번만 하는가."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from rra.domain.models.periodical import LaneResult, ScheduledTry, SourceFailure
from rra.domain.models.periodical_settings import PeriodicalSettings, ScheduleSettings, ScheduleSlot
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_schedule as rules
from tests.periodicals import settings

KST = rules.KST


def cfg(weekly=True, monthly=True, **update):
    schedule = ScheduleSettings(
        weekly=ScheduleSlot(enabled=weekly, weekday="mon", at="01:00"),
        monthly=ScheduleSlot(enabled=monthly, weekday="wed", at="01:00"),
        **update,
    )
    return settings(schedule=schedule)


def at(y, m, d, hour=1, minute=0, second=0):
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
        ("monthly", date(2026, 12, 15), at(2027, 1, 6)),  # 12월호
        ("monthly", date(2027, 1, 15), at(2027, 2, 3)),
        ("monthly", date(2027, 2, 15), at(2027, 3, 3)),
        ("monthly", date(2027, 4, 15), at(2027, 5, 5)),
    ],
)
def test_when_each_period_gets_its_turn(kind, day, turn):
    assert rules.turn_of(periods.period_of(kind, day), cfg()).at == turn


def test_a_turn_starts_at_one_and_not_a_minute_earlier():
    last, before = weekly(2027, 1, 5), weekly(2026, 12, 29)
    c = cfg(monthly=False)
    assert due(at(2027, 1, 11, 0, 59), c) == [] and due(at(2027, 1, 11), c) == [last]
    assert due(at(2027, 1, 11, 0, 59, 45), c) == [last]  # launchd 가 조금 일찍 불렀다
    # 늦게라도 하는 날수를 늘리면 01:00 전에는 아직 그 앞의 차례가 최근 것이다
    longer = cfg(monthly=False, catch_up_days=7)
    assert waiting(at(2027, 1, 11, 0, 59), longer) == [before]


def waiting(now, c, tried=()):
    return [t.issue for t in rules.left(c, now, [ScheduledTry(issue=i) for i in tried])]


@pytest.mark.parametrize(
    ("hour", "minute", "second", "starts"),
    [
        (0, 0, 0, False),
        (0, 59, 29, False),
        (0, 59, 30, True),
        (1, 0, 0, True),
        (3, 29, 59, True),
        (3, 30, 0, False),
        (9, 0, 0, False),  # 아침에 켜거나 깨어났다
        (23, 59, 45, False),
    ],
)
def test_nothing_starts_outside_the_window_and_the_turn_is_kept(hour, minute, second, starts):
    now, c = at(2027, 1, 11, hour, minute, second), cfg(monthly=False)
    turn = weekly(2027, 1, 5)
    assert due(now, c) == ([turn] if starts else [])
    assert rules.open_now(c, now.astimezone(UTC)) is starts
    if hour:
        assert waiting(now, c) == [turn]
        assert due(at(2027, 1, 12), c) == [turn]  # 다음 날 한 번
        assert due(at(2027, 1, 12), c, [turn]) == []


def test_a_time_outside_the_window_is_refused_in_the_settings():
    for bad in ("00:59", "03:30", "05:30"):
        with pytest.raises(ValueError):
            ScheduleSettings(weekly=ScheduleSlot(at=bad))


def test_a_turn_is_done_once_whatever_came_of_it():
    now = at(2027, 1, 11)
    for result in ("running", "failed", "existed", "no_items", "made"):
        tries = [ScheduledTry(issue=weekly(2027, 1, 5), result=result)]
        assert rules.due(cfg(monthly=False), now, tries) == []


def test_only_the_latest_missed_turn_is_caught_up():
    """세 주를 꺼 두었다가 켜도 하나만."""
    assert due(at(2027, 2, 17), cfg(monthly=False)) == [weekly(2027, 2, 10)]


def test_a_turn_missed_for_too_long_is_not_done():
    c = cfg(weekly=False)
    assert due(at(2027, 2, 3), c) == ["monthly-202701"]
    assert due(at(2027, 2, 9, 1, 0, 20), c) == ["monthly-202701"]  # 엿새째, 몇 초 늦게 불려도
    assert due(at(2027, 2, 10), c) == []


def test_a_turn_that_was_never_done_is_shown():
    turn, now = weekly(2027, 1, 5), at(2027, 1, 18, 9)
    c = cfg(starts_on=date(2027, 1, 11))
    assert rules.missed("weekly", c, at(2027, 1, 17, 9), ()) == ""  # 아직 할 수 있다
    assert rules.missed("weekly", c, now, ()) == turn
    assert rules.missed("weekly", c, now, {turn}) == ""  # 해 보았거나 사람이 만들었다
    assert rules.missed("monthly", c, at(2027, 2, 9, 9), ()) == ""
    assert rules.missed("monthly", c, at(2027, 2, 10, 9), ()) == "monthly-202701"
    assert rules.missed("weekly", cfg(weekly=False), now, ()) == ""
    assert rules.missed("monthly", c, now, ()) == ""  # starts_on 앞의 차례는 놓친 것이 아니다


def test_a_put_off_turn_is_the_next_time_shown():
    c, turn = cfg(starts_on=date(2027, 1, 11)), weekly(2027, 1, 5)
    for now in (at(2027, 1, 11, 9), at(2027, 1, 11, 23, 59), at(2027, 1, 12, 0, 30)):
        assert rules.upcoming("weekly", c, now) == at(2027, 1, 12)
    done = [ScheduledTry(issue=turn, result="failed")]
    assert rules.upcoming("weekly", c, at(2027, 1, 11, 9), done) == at(2027, 1, 18)
    assert rules.upcoming("weekly", c, at(2027, 1, 17, 9)) == at(2027, 1, 18)
    assert rules.upcoming("monthly", c, at(2027, 1, 11, 9)) == at(2027, 2, 3)


def test_the_first_turns_with_the_settings_in_this_repository():
    """켠 뒤의 첫 차례 — 주간은 1월 4~10일 호, 월간은 1월호(1~31일)."""
    path = Path(__file__).parents[2] / "config" / "periodicals.yaml"
    c = PeriodicalSettings.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    assert c.schedule.weekly.enabled and c.schedule.monthly.enabled
    tries, starts = [], []
    now = datetime(2026, 12, 31, 0, 0, tzinfo=UTC)
    while now < datetime(2027, 2, 4, tzinfo=UTC):  # 한 시간마다 불러도 이때만 시작한다
        for turn in rules.due(c, now, tries):
            tries.append(ScheduledTry(issue=turn.issue))
            days = (turn.period.start.isoformat(), turn.period.end.isoformat())
            starts.append((now.astimezone(KST).isoformat()[:16], turn.issue, *days))
        now += timedelta(hours=1)
    assert starts == [
        ("2027-01-11T01:00", "weekly-20270104", "2027-01-04", "2027-01-10"),
        ("2027-01-18T01:00", "weekly-20270111", "2027-01-11", "2027-01-17"),
        ("2027-01-25T01:00", "weekly-20270118", "2027-01-18", "2027-01-24"),
        ("2027-02-01T01:00", "weekly-20270125", "2027-01-25", "2027-01-31"),
        ("2027-02-03T01:00", "monthly-202701", "2027-01-01", "2027-01-31"),
    ]
    assert rules.upcoming("weekly", c, at(2026, 12, 31)) == at(2027, 1, 11)
    assert rules.upcoming("monthly", c, at(2026, 12, 31)) == at(2027, 2, 3)
    # 01:00 에 시작해 시간 상한까지 걸려도 05:00 전에 끝난다
    closes = datetime.fromisoformat(f"2027-01-11T{c.schedule.window.closes}")
    assert (closes + timedelta(minutes=c.schedule.limit_minutes)).hour < 5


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
    assert due(datetime(2027, 1, 10, 16, 0, tzinfo=UTC)) == due(at(2027, 1, 11))
    assert weekly(2027, 1, 5) in due(datetime(2027, 1, 10, 16, 0, tzinfo=UTC))


def test_every_turn_of_a_year_is_done_once_by_the_launchd_calls():
    c, tries, done = cfg(starts_on=date(2027, 1, 11)), [], []
    now = at(2027, 1, 1)
    while now < at(2028, 1, 1):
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
        (at(2027, 1, 11, 0, 59), at(2027, 1, 11), at(2027, 2, 3)),
        (at(2027, 1, 11), at(2027, 1, 18), at(2027, 2, 3)),
        (at(2027, 2, 3), at(2027, 2, 8), at(2027, 3, 3)),
    ],
)
def test_the_next_time_shown(now, week, month):
    c = cfg(starts_on=date(2027, 1, 11))
    tries = [ScheduledTry(issue=t.issue) for t in rules.left(c, now, [])]
    assert rules.upcoming("weekly", c, now, tries) == week
    assert rules.upcoming("monthly", c, now, tries) == month
    assert rules.upcoming("weekly", cfg(weekly=False), now) is None


def test_no_answer_from_any_source_is_not_the_same_as_no_news():
    down = SourceFailure(source="a", reason="connection")
    quiet = LaneResult(lane="news", asked=["a", "b"], failed=[down])
    assert rules.nothing_found([quiet]) == "no_items"
    assert rules.nothing_found([LaneResult(lane="news", asked=["a"], failed=[down])]) == "failed"
    assert rules.nothing_found([]) == "no_items"


def test_every_reason_has_plain_words():
    from typing import get_args

    from rra.domain.models.periodical_records import FailWhy

    assert set(rules.FAIL_LABELS) == set(get_args(FailWhy))
    for words in rules.FAIL_LABELS.values():
        assert words.endswith("다.") or words.endswith("십시오.")
        assert not set(words.replace("AI", "")) & set(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
        )
    assert rules.fail_label("더 새 버전의 까닭") == "" == rules.fail_label("")
    assert rules.FAIL_LABELS["time"] in rules.inbox_title("failed", why="time")


def test_every_result_has_a_label_and_only_four_letters_go_out():
    from typing import get_args

    from rra.domain.models.periodical import TryResult

    assert set(rules.RESULT_LABELS) == set(get_args(TryResult))
    told = {r: rules.letter(r) for r in get_args(TryResult)}
    assert {r for r, x in told.items() if x is None} == {"running", "existed", "taken"}
    assert len({x for x in told.values() if x}) == 4
