"""API 가 뜨고 꺼질 때의 알림 (ADR 0093) — 주기 확인을 켜고 끄는 것, 끝날 때 남은 메일.

`httpx.ASGITransport` 는 lifespan 을 돌리지 않는다 — 여기서는 `app.router.lifespan_context` 로
직접 지난다. 실제로 기다리지 않는다(가짜 잠·가짜 시계).
"""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest

from rra.adapters.fake.notify import MemoryJobState
from rra.application.services.daily_jobs import LOOP_KEY, DailyJobs
from rra.domain.models.notification import MailNote, Notification
from rra.domain.rules.notify import DailySettings
from tests.entrypoints.test_notifications_api import SMTP_ENV
from tests.entrypoints.test_projects_api import make_settings
from tests.fakes import FakeMailSender, FakeTaskRunner
from tests.ids import new_notification_id


@pytest.fixture(autouse=True)
def no_mail_env(monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


async def test_lifespan_starts_the_periodic_check_and_stops_it(tmp_path, monkeypatch):
    """주기 확인을 켠 조립 — 앱이 뜨면 돌기 시작하고(정한 시각 뒤 하루 한 번), 꺼지면 멈춘다."""
    from rra import composition

    runner = FakeTaskRunner()
    wake = asyncio.Event()
    ticks: list[float] = []

    async def sleep(seconds):  # 가짜 잠 — 시험이 깨울 때까지
        ticks.append(seconds)
        wake.clear()
        await wake.wait()

    clock = {"now": datetime(2026, 12, 19, 7, 0)}
    jobs = DailyJobs(
        MemoryJobState(),
        settings=DailySettings(check_minutes=10),
        tasks=runner,
        now=lambda: clock["now"],
        sleep=sleep,
        periodic=True,
    )
    monkeypatch.setattr(composition, "build_daily_jobs", lambda settings=None, **kw: jobs)
    app = composition.build_api(make_settings(tmp_path, core_only=True))
    ctx = app.state.api_context
    assert ctx.daily_jobs is jobs
    ran: list = []

    async def job(today):
        ran.append(today)

    ctx.add_daily_job("deadlines", job, label="기한 알림")
    assert not runner.is_running(LOOP_KEY)  # 뜨기 전에는 돌지 않는다

    async def tick():
        wake.set()
        for _ in range(20):
            await asyncio.sleep(0)

    async with app.router.lifespan_context(app):
        assert runner.is_running(LOOP_KEY)
        await tick()
        assert ticks[0] == 600.0 and ran == []  # 07:00 — 아직 시각 전
        clock["now"] = datetime(2026, 12, 19, 8, 10)
        await tick()
        assert [d.isoformat() for d in ran] == ["2026-12-19"]
        await tick()
        assert len(ran) == 1  # 같은 날 다시 돌지 않는다
        loop_task = runner.tasks[LOOP_KEY]
    for _ in range(20):
        await asyncio.sleep(0)
    assert loop_task.cancelled() and not runner.is_running(LOOP_KEY)  # 꺼지면 멈춘다
    assert runner.cancelled == [LOOP_KEY]


async def test_fake_mode_never_starts_the_periodic_check(tmp_path):
    from rra.composition import build_api

    app = build_api(make_settings(tmp_path, core_only=True))
    ctx = app.state.api_context

    async def job(today):
        return None

    ctx.add_daily_job("deadlines", job)
    async with app.router.lifespan_context(app):
        assert not ctx.daily_jobs.tasks.is_running(LOOP_KEY)


async def test_shutdown_cancels_mail_still_waiting_and_records_it(tmp_path, monkeypatch):
    """꺼질 때 다시 보내기를 기다리던 메일은 취소하고 실패 기록에 남긴다(조용히 사라지지 않는다)."""
    from rra.composition import build_api

    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = build_api(make_settings(tmp_path, core_only=True))
    router = app.state.api_context.notifier
    router.mail = FakeMailSender(fail=["connect"])
    router.settings = router.settings.model_copy(update={"shutdown_grace_seconds": 0.01})

    async def never(seconds):
        await asyncio.Event().wait()

    router._sleep = never
    note = Notification(
        id=new_notification_id(),
        audience="admin",
        kind="feedback",
        title="건의",
        link="/admin",
        mail=MailNote(subject="[Research Studio] 건의", lines=["지어낸 내용"]),
    )
    async with app.router.lifespan_context(app):
        out = await router.notify(note)
        assert out[1].status == "queued"
        for _ in range(20):
            await asyncio.sleep(0)
        assert router.pending == 1  # 첫 시도는 실패했고 다시 보내기를 기다린다
    assert router.pending == 0
    assert [(f.error, f.attempt, f.final) for f in router.failures.recent()] == [
        ("cancelled", 2, True),
        ("connect", 1, False),
    ]
