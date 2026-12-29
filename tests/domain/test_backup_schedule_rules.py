"""빠진 정기 백업 판정 (ADR 0129) — 순수 함수."""

from datetime import date, datetime, timedelta

import pytest
from pydantic import ValidationError

from rra.domain.rules import backup_schedule as rules
from rra.domain.rules.backup_schedule import BackupCopy, BackupSettings, WatchState, judge

CFG = BackupSettings(enabled=True)


def d(day, hour=3, minute=30, second=5):
    return datetime(2026, 12, day, hour, minute, second)


def copies(*ats, broken=()):
    return [BackupCopy(f"rra-{at:%Y%m%d-%H%M%S}.sqlite", at, at not in broken) for at in ats]


def days(verdict):
    return [x.day for x in verdict.missed]


def test_nothing_missed_and_redeploy_during_the_day_does_nothing():
    for hour in (4, 9, 23):
        v = judge(copies(d(27), d(28)), d(28, hour), CFG, seen=None)
        assert (days(v), v.due, v.last) == ([], False, d(28))


def test_grace_edges_around_the_regular_time():
    have = copies(d(27))
    for at in (d(28, 3, 20), d(28, 3, 30), d(28, 4, 14, 59)):  # 직전·직후·여유 안
        v = judge(have, at, CFG, seen=None)
        assert days(v) == [] and not v.due, at
    v = judge(have, d(28, 4, 15, 0), CFG, seen=None)
    assert days(v) == [28] and v.due


def test_machine_off_for_days_and_across_midnight():
    v = judge(copies(d(24)), d(27, 0, 10), CFG, seen=None)
    assert days(v) == [25, 26] and v.due  # 27일 것은 아직 때가 아니다


def test_old_hole_before_the_last_copy_is_not_reported_again():
    have = copies(d(23), d(24), d(26), d(27), d(28))
    assert days(judge(have, d(28, 9), CFG, seen=None)) == []
    assert days(judge(have, d(28, 9), CFG, seen=d(27))) == []


def test_hole_filled_by_the_regular_backup_before_the_first_look_is_still_found():
    """25일 내내 꺼졌다가 26일 정기 시각 직전에 켜지면 앱이 살펴보기 전에 정기 백업이 먼저 된다."""
    v = judge(copies(d(23), d(24), d(26)), d(26, 3, 32), CFG, seen=d(24))
    assert days(v) == [25] and not v.due


def test_late_copy_covers_its_day_and_early_tolerance_is_five_minutes():
    v = judge(copies(d(24), d(25, 9), d(26)), d(26, 9), CFG, seen=d(24))
    assert days(v) == []
    assert not judge(copies(d(27), d(28, 3, 25, 0)), d(28, 9), CFG, seen=None).due
    assert judge(copies(d(27), d(28, 3, 24, 59)), d(28, 9), CFG, seen=None).due


def test_broken_copy_counts_as_missing():
    v = judge(copies(d(27), d(28), broken=[d(28)]), d(28, 9), CFG, seen=None)
    assert days(v) == [28] and v.due and v.last == d(27)


def test_no_whole_copy_at_all():
    assert judge([], d(28), CFG, seen=None) == rules.Verdict(None, (), True)
    assert judge(copies(d(28), broken=[d(28)]), d(28, 9), CFG, seen=None).due


def test_clock_that_went_ahead_and_came_back():
    ahead = datetime(2027, 3, 1, 9, 0)
    v = judge(copies(d(27), ahead), d(28, 9), CFG, seen=ahead)
    assert days(v) == [28] and v.due and v.last == d(27)
    # 한두 시간 되돌아간 것(서머타임 끝)은 믿는다
    assert not judge(copies(d(28, 9)), d(28, 8), CFG, seen=None).due


def test_dst_days_count_by_the_wall_clock():
    """미국 서머타임 시작일(23시간)·끝(25시간)에도 하루에 한 몫이다."""
    for start in (datetime(2026, 3, 7, 3, 30, 5), datetime(2026, 10, 31, 3, 30, 5)):
        have = [BackupCopy(str(i), start + timedelta(days=i), True) for i in range(3)]
        v = judge(have, start + timedelta(days=2, hours=6), CFG, seen=start)
        assert v.missed == () and not v.due


def test_days_older_than_the_kept_copies_are_unknown_not_missing():
    have = copies(*(d(x) for x in range(20, 27)))  # 7벌 — 앞의 것은 정리됐다
    assert days(judge(have, d(26, 9), CFG, seen=d(10))) == []
    assert days(judge(have[1:], d(26, 9), CFG, seen=d(18))) == [19, 20]  # 6벌 — 정리된 적 없다


def test_retry_interval():
    assert rules.may_try(WatchState(), d(28), CFG)
    assert not rules.may_try(WatchState(tried_at=d(28, 9, 0)), d(28, 9, 59), CFG)
    assert rules.may_try(WatchState(tried_at=d(28, 9, 0, 0)), d(28, 10, 0, 0), CFG)
    assert rules.may_try(WatchState(tried_at=d(29)), d(28), CFG)  # 시계가 되돌아갔다


def test_space_needs_room_for_the_copy_and_the_reserve():
    cfg = BackupSettings(min_free_mb=100)
    assert not rules.enough_space((100 << 20) + 1199, 1000, cfg)
    assert rules.enough_space((100 << 20) + 1200, 1000, cfg)


def test_rotation_drops_broken_copies_before_whole_ones():
    family = [("a", True), ("b", True), ("c", False), ("d", False), ("e", True)]
    assert rules.to_remove(family, 4, current="e") == ["c"]
    assert rules.to_remove(family, 2, current="e") == ["a", "c", "d"]
    assert rules.to_remove([("a", True), ("b", False)], 1, current="b") == []
    assert rules.to_remove(family, 5, current="e") == rules.to_remove(family, 0, current="e") == []


def test_texts_name_the_days_and_nothing_internal():
    days_ = [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 5)]
    assert rules.days_text(days_) == "12월 30일~1월 1일(3일), 1월 5일"
    assert rules.days_text([date(2026, 12, 25), date(2026, 12, 26)]) == "12월 25일~26일(2일)"
    many = [date(2026, 12, x) for x in range(1, 16, 2)]
    assert rules.days_text(many).endswith("12월 9일 외 3일")
    state = WatchState(missed=[date(2026, 12, 25)])
    done = rules.done_text(state, d(26, 9, 12))
    assert done == "정기 백업이 빠졌습니다: 12월 25일. 12월 26일 09:12에 백업을 마쳤습니다."
    for why in ("disk", "timeout", "failed", "x"):
        text = rules.failed_text(state, why, CFG)
        assert "12월 25일" in text and "60분마다" in text
        assert not any(bad in text for bad in ("/", "rra", "launchd", "sqlite", why))
    assert "하나도 없었습니다" in rules.done_text(WatchState(none_left=True), d(26))


def test_settings_reject_unknown_keys_and_bad_clock():
    assert BackupSettings().enabled is False
    for bad in ({"run_at": "25:00"}, {"keep": 0}, {"typo": 1}):
        with pytest.raises(ValidationError):
            BackupSettings(**bad)


def test_damaged_copies_are_retried_once_a_day():
    state = WatchState(tried_at=d(28, 9), tried_why="damaged")
    assert not rules.may_try(state, d(29, 8, 59), CFG)
    assert rules.may_try(state, d(29, 9), CFG)
    assert [rules.every_text(m) for m in (60, 1440, 2880)] == [
        "60분마다",
        "하루에 한 번",
        "2일에 한 번",
    ]


def test_a_damaged_new_copy_never_costs_a_whole_old_one():
    good = [(f"{n:02d}", True) for n in range(7)]
    new = ("20", False)
    assert rules.to_remove([*good, new], 7, current="20") == []
    assert rules.to_remove([*good, ("18", False), ("19", False), new], 7, current="20") == [
        "18",
        "19",
    ]
    assert rules.to_remove([("00", True), new], 1, current="20") == []


def test_why_there_is_no_usable_copy():
    old = copies(d(27))
    assert rules.why_no_copy(old, old) == "failed"
    assert rules.why_no_copy(old, copies(d(27), d(28), broken=(d(28),))) == "damaged"
    broken = copies(d(27), broken=(d(27),))
    assert rules.why_no_copy(broken, broken) == "failed"  # 전부터 있던 것


def test_waiting_for_another_backup():
    assert rules.waiting_since(WatchState(), d(28)) == d(28)
    assert rules.waiting_since(WatchState(busy_since=d(27)), d(28)) == d(27)
    assert rules.waiting_since(WatchState(busy_since=d(29)), d(28)) == d(28)
    assert not rules.stuck(d(28, 9, 0), d(28, 9, 59), CFG)
    assert rules.stuck(d(28, 9, 0), d(28, 10, 0), CFG)


@pytest.mark.parametrize("name", ["seen", "tried_at", "busy_since"])
def test_a_time_with_a_zone_is_dropped(name):
    state = WatchState.model_validate({name: "2026-12-20T03:30:00Z", "missed": ["2026-12-20"]})
    assert getattr(state, name) is None and state.missed == [date(2026, 12, 20)]
