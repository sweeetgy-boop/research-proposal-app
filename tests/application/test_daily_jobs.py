"""하루 한 번 할 일 (ADR 0093) — 시계를 주입해 직접 돌린다."""

from __future__ import annotations

import logging
from datetime import date, datetime

import pytest

from rra.adapters.fake.notify import MemoryJobState
from rra.application.services.daily_jobs import LOOP_KEY, DailyJobs
from rra.domain.rules.notify import DailySettings
from tests.fakes import FakeTaskRunner


def at(hour, minute=0, day=19):
    return datetime(2026, 12, day, hour, minute)


def make(**over):
    state = MemoryJobState()
    return DailyJobs(state, **over), state


def recorder(calls, name):
    async def job(today):
        calls.append((name, today))

    return job


async def test_runs_once_a_day_after_the_set_time():
    jobs, state = make()
    calls: list = []
    jobs.add("deadlines", recorder(calls, "deadlines"), label="기한 알림")
    assert await jobs.run_due(at(7, 59)) == {} and calls == []  # 시각 전
    ran = await jobs.run_due(at(8, 0))
    assert list(ran) == ["deadlines"] and ran["deadlines"].status == "ok"
    assert calls == [("deadlines", date(2026, 12, 19))]
    assert await jobs.run_due(at(8, 10)) == {} and await jobs.run_due(at(23, 59)) == {}
    assert len(calls) == 1  # 같은 날 두 번 돌지 않는다
    assert list(await jobs.run_due(at(8, 0, day=20))) == ["deadlines"]  # 다음 날
    assert state.load()["deadlines"].date == "2026-12-20"
    assert jobs.rows() == [{"label": "기한 알림", "date": "2026-12-20", "status": "ok"}]


async def test_state_survives_a_restart():
    jobs, state = make()
    calls: list = []
    jobs.add("deadlines", recorder(calls, "a"))
    await jobs.run_due(at(9))
    again = DailyJobs(state)  # 프로세스를 다시 띄움 — 같은 상태 파일
    again.add("deadlines", recorder(calls, "b"))
    assert await again.run_due(at(10)) == {} and len(calls) == 1


async def test_backup_window_is_skipped():
    jobs, _ = make(settings=DailySettings(run_at="00:00"))
    calls: list = []
    jobs.add("deadlines", recorder(calls, "x"))
    for clock in ((2, 30), (3, 0), (3, 30)):
        assert await jobs.run_due(at(*clock)) == {}
    assert list(await jobs.run_due(at(3, 31))) == ["deadlines"]


async def test_one_failing_job_does_not_stop_the_others(caplog):
    jobs, state = make()
    calls: list = []

    async def broken(today):
        raise RuntimeError("fixture-secret 내용")

    jobs.add("alpha", broken)
    jobs.add("beta", recorder(calls, "beta"))
    with caplog.at_level(logging.WARNING):
        ran = await jobs.run_due(at(9))
    assert {k: v.status for k, v in ran.items()} == {"alpha": "failed", "beta": "ok"}
    assert ran["alpha"].error == "RuntimeError" and calls == [("beta", date(2026, 12, 19))]
    assert "notify.daily.failed job=alpha error=RuntimeError" in caplog.text
    assert "fixture-secret" not in caplog.text
    # 실패한 일도 그날은 다시 돌리지 않는다 — 손으로는 돌릴 수 있다
    assert await jobs.run_due(at(10)) == {}
    assert state.load()["alpha"].status == "failed"
    manual = await jobs.run("beta", now=at(10))
    assert list(manual) == ["beta"] and len(calls) == 2
    assert set(await jobs.run(now=at(7))) == {"alpha", "beta"}  # 전부, 시각 전이어도
    with pytest.raises(KeyError):
        await jobs.run("nope")


async def test_names_are_checked_when_registering():
    jobs, _ = make()
    jobs.add("deadlines", recorder([], "x"))
    with pytest.raises(ValueError, match="겹칩니다"):
        jobs.add("deadlines", recorder([], "y"))
    for bad in ("Deadlines", "a-b", "", "../x"):
        with pytest.raises(ValueError):
            jobs.add(bad, recorder([], "z"))
    with pytest.raises(TypeError):
        jobs.add("other", None)
    assert jobs.names == ["deadlines"]


async def test_periodic_check_is_off_unless_composition_turns_it_on():
    runner = FakeTaskRunner()
    off, _ = make(tasks=runner)
    off.add("deadlines", recorder([], "x"))
    assert off.start() is False and runner.submitted == []

    ticks: list[float] = []
    calls: list = []

    class Stop(Exception):
        pass

    async def sleep(seconds):
        ticks.append(seconds)
        if len(ticks) > 2:
            raise Stop

    on, _ = make(
        tasks=runner,
        periodic=True,
        sleep=sleep,
        now=lambda: at(9),
        settings=DailySettings(check_minutes=10),
    )
    assert on.start() is False  # 걸린 일이 없으면 띄우지 않는다
    on.add("deadlines", recorder(calls, "x"))
    assert on.start() is True and runner.submitted == [LOOP_KEY]
    assert on.start() is True and runner.submitted == [LOOP_KEY]  # 두 번 띄우지 않는다
    with pytest.raises(Stop):
        await runner.tasks[LOOP_KEY]
    assert ticks == [600.0, 600.0, 600.0] and len(calls) == 1  # 10분마다 보되 하루 한 번
    on.stop()
