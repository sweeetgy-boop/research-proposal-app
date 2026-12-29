"""하루 한 번 할 일 (ADR 0093) — 시계를 주입해 직접 돌린다."""

from __future__ import annotations

import logging
from datetime import date, datetime

import pytest

from rra.adapters import system
from rra.adapters.fake.notify import MemoryJobState
from rra.application.services.daily_jobs import LOOP_KEY, DailyJobs
from rra.domain.rules.notify import DailySettings
from tests.fakes import FakeTaskRunner


def at(hour, minute=0, day=19):
    return datetime(2026, 12, day, hour, minute)


def make(**over):
    state = MemoryJobState()
    return DailyJobs(state, **{"now": system.local_now_with_zone, **over}), state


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
    again = DailyJobs(
        state, now=system.local_now_with_zone
    )  # 프로세스를 다시 띄움 — 같은 상태 파일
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
    # 손으로 돌려도 오늘 이미 돈 일은 건너뛴다 — 다시 돌리려면 force
    manual = await jobs.run("beta", now=at(10))
    assert manual.ran == {} and manual.skipped == ["beta"] and len(calls) == 1
    forced = await jobs.run("beta", now=at(10), force=True)
    assert list(forced.ran) == ["beta"] and forced.skipped == [] and len(calls) == 2
    everything = await jobs.run(now=at(11), force=True)
    assert set(everything.ran) == {"alpha", "beta"} and len(calls) == 3
    with pytest.raises(KeyError):
        await jobs.run("nope")


class BrokenState(MemoryJobState):
    """기록을 쓰지 못하는 저장소(디스크 가득 등)."""

    def save(self, name, run):
        raise PermissionError("fixture")

    def claim(self, name, run):
        raise PermissionError("fixture")


async def test_job_does_not_run_at_all_when_the_start_cannot_be_recorded(caplog):
    """돌린 기록을 남기지 못하면 돌리지 않는다 — 확인할 때마다 같은 알림이 되풀이되지 않게."""
    jobs = DailyJobs(BrokenState(), now=system.local_now_with_zone)
    calls: list = []
    jobs.add("deadlines", recorder(calls, "x"))
    with caplog.at_level(logging.WARNING):
        for minute in (0, 10, 20):
            assert await jobs.run_due(at(9, minute)) == {}
    assert calls == [] and "notify.daily.state_failed job=deadlines" in caplog.text


async def test_two_runners_sharing_the_state_run_a_job_once():
    """API 의 주기 확인과 손으로 띄운 다른 프로세스가 같은 날 같은 일을 함께 잡지 못한다."""
    state = MemoryJobState()
    calls: list = []
    first, second = (
        DailyJobs(state, now=system.local_now_with_zone),
        DailyJobs(state, now=system.local_now_with_zone),
    )
    first.add("deadlines", recorder(calls, "first"))
    second.add("deadlines", recorder(calls, "second"))
    await first.run_due(at(9))
    assert await second.run_due(at(9)) == {} and [name for name, _ in calls] == ["first"]


async def test_a_job_cut_off_midway_is_not_repeated_that_day():
    import asyncio

    jobs, state = make()
    started = asyncio.Event()

    async def slow(today):
        started.set()
        await asyncio.sleep(60)

    jobs.add("deadlines", slow)
    task = asyncio.ensure_future(jobs.run_due(at(9)))
    await started.wait()
    task.cancel()  # 도는 중에 API 가 꺼졌다
    with pytest.raises(asyncio.CancelledError):
        await task
    assert state.load()["deadlines"].status == "started"
    again = DailyJobs(state, now=system.local_now_with_zone)
    calls: list = []
    again.add("deadlines", recorder(calls, "again"))
    assert await again.run_due(at(10)) == {} and calls == []
    assert list(await again.run_due(at(9, day=20))) == ["deadlines"]  # 다음 날은 돈다


async def test_later_jobs_wait_when_an_earlier_one_runs_into_the_backup_window():
    """앞의 일이 오래 걸려 돌리지 않는 시간대에 들어서면 남은 일은 그 시간대가 지난 뒤에 돈다."""
    clock = {"now": at(2, 25)}
    calls: list = []
    jobs = DailyJobs(
        MemoryJobState(), settings=DailySettings(run_at="02:00"), now=lambda: clock["now"]
    )

    async def long_job(today):
        calls.append("alpha")
        clock["now"] = at(2, 35)  # 10분 걸렸다

    jobs.add("alpha", long_job)
    jobs.add("beta", recorder(calls, "beta"))
    assert list(await jobs.run_due()) == ["alpha"] and calls == ["alpha"]
    clock["now"] = at(3, 31)
    assert list(await jobs.run_due()) == ["beta"]


async def test_manual_run_is_refused_in_the_backup_window():
    from rra.application.services.daily_jobs import QuietHours

    jobs, state = make()
    calls: list = []
    jobs.add("deadlines", recorder(calls, "x"))
    assert jobs.quiet(at(3, 0)) and not jobs.quiet(at(9))
    with pytest.raises(QuietHours):
        await jobs.run(now=at(3, 0))
    assert calls == [] and state.load() == {}


async def test_manual_run_and_the_periodic_check_do_not_both_run_a_job():
    """명령으로 먼저 돌렸으면 주기 확인이 건너뛰고, 주기 확인이 먼저 돌렸으면 명령이 건너뛴다."""
    jobs, state = make()
    calls: list = []
    jobs.add("deadlines", recorder(calls, "x"))
    early = await jobs.run(now=at(7))  # 시각 전이어도 손으로는 돈다
    assert list(early.ran) == ["deadlines"] and state.load()["deadlines"].status == "ok"
    assert await jobs.run_due(at(8, 10)) == {} and len(calls) == 1

    await jobs.run_due(at(8, 10, day=20))  # 다음 날 — 주기 확인이 먼저
    again = await jobs.run(now=at(8, 30, day=20))
    assert again.ran == {} and again.skipped == ["deadlines"] and len(calls) == 2


async def test_a_job_that_never_ends_is_cut_off_and_the_rest_still_run(caplog):
    import asyncio

    jobs, state = make(job_timeout=0.02)
    calls: list = []

    async def stuck(today):
        await asyncio.Event().wait()

    jobs.add("alpha", stuck)
    jobs.add("beta", recorder(calls, "beta"))
    with caplog.at_level(logging.WARNING):
        ran = await asyncio.wait_for(jobs.run_due(at(9)), timeout=2)
    assert {k: (v.status, v.error) for k, v in ran.items()} == {
        "alpha": ("failed", "TimeoutError"),
        "beta": ("ok", ""),
    }
    assert calls == [("beta", date(2026, 12, 19))]
    assert state.load()["alpha"].status == "failed"
    assert "notify.daily.failed job=alpha error=TimeoutError" in caplog.text
    # 기본 제한은 설정에서 온다
    assert DailyJobs(MemoryJobState(), now=system.local_now_with_zone).job_timeout == 600.0
    assert (
        DailyJobs(
            MemoryJobState(),
            settings=DailySettings(job_timeout_minutes=3),
            now=system.local_now_with_zone,
        ).job_timeout
        == 180
    )


async def test_one_broken_check_does_not_stop_the_periodic_loop(caplog):
    """확인이 한 번 깨져도(상태 파일을 못 읽는 등) 다음 확인은 돈다 — 조용히 죽지 않는다."""

    class Flaky(MemoryJobState):
        reads = 0

        def load(self):
            type(self).reads += 1
            if type(self).reads == 1:
                raise OSError("fixture-secret path")
            return super().load()

    class Stop(Exception):
        pass

    ticks: list[float] = []

    async def sleep(seconds):
        ticks.append(seconds)
        if len(ticks) > 2:
            raise Stop

    calls: list = []
    runner = FakeTaskRunner()
    jobs = DailyJobs(Flaky(), tasks=runner, periodic=True, sleep=sleep, now=lambda: at(9))
    jobs.add("deadlines", recorder(calls, "x"))
    with caplog.at_level(logging.WARNING):
        assert jobs.start() is True
        with pytest.raises(Stop):
            await runner.tasks[LOOP_KEY]
    assert "notify.daily.check_failed error=OSError" in caplog.text
    assert "fixture-secret" not in caplog.text
    assert len(calls) == 1  # 첫 확인은 깨졌고 둘째 확인에서 돌았다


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
