"""`rra notify status|run-daily` (ADR 0093) — 값은 출력하지 않는다(항목 이름·날짜·결과만)."""

from __future__ import annotations

import json
from datetime import datetime

import pytest

from rra.adapters import system
from rra.adapters.fake.notify import MemoryJobState
from rra.adapters.notify import FileJobState
from rra.domain.models.notification import JobRun
from rra.entrypoints import cli, cli_notify
from tests.entrypoints.test_notifications_api import SMTP_ENV
from tests.entrypoints.test_projects_api import make_settings
from tests.ids import new_notification_id


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
    made = make_settings(tmp_path, core_only=True).model_copy(update={"fake_llm": False})
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    return made


def test_status_names_missing_settings_and_last_runs(settings, capsys, tmp_path):
    FileJobState(tmp_path / "data" / "notifications").save(
        "deadlines", JobRun(date="2026-12-19", status="ok")
    )
    assert cli.main(["notify", "status"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "알림: 켜짐" in out and "메일 설정 필요" in out
    assert "SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, FEEDBACK_EMAIL_TO" in out
    assert "deadlines: 2026-12-19 완료" in out and "매일 08:00" in out


def test_status_never_prints_values(tmp_path, monkeypatch, capsys):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("FEEDBACK_EMAIL_TO")
    made = make_settings(tmp_path, core_only=True).model_copy(update={"fake_llm": False})
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    assert cli.main(["notify", "status"]) == cli.EXIT_OK
    assert cli.main(["notify", "status", "--json"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "메일: 보낼 수 있음" in out and "FEEDBACK_EMAIL_TO" in out
    assert "관리자 화면의 알림함에만" in out
    for value in SMTP_ENV.values():
        assert value not in out
    status = json.loads(out[out.index("{") :])
    assert status["mail_ready"] is True and status["missing"] == ["FEEDBACK_EMAIL_TO"]
    assert set(status) == {"enabled", "mail_ready", "admin_mail_ready", "missing", "run_at", "jobs"}


def test_run_daily_runs_registered_jobs_and_prints_names_only(tmp_path, monkeypatch, capsys):
    made = make_settings(tmp_path, core_only=True)  # 가짜 모드 조립(외부 호출 없음)
    monkeypatch.setattr("rra.composition.load_settings", lambda: made)
    assert cli.main(["notify", "run-daily"]) == cli.EXIT_OK
    assert "걸린 일이 없습니다" in capsys.readouterr().out

    from rra import composition

    ran: list = []
    clock = {"now": datetime(2026, 12, 19, 9, 0)}  # 시험이 도는 시각과 무관하게
    real = composition.build_api
    state = MemoryJobState()

    def build_with_jobs(settings=None, **kw):
        app = real(settings, **kw)
        ctx = app.state.api_context

        async def ok(today):
            ran.append(("ok", today))

        async def broken(today):
            raise RuntimeError("지어낸 내용 fixture-secret")

        ctx.add_daily_job("deadlines", ok, label="기한 알림")
        ctx.add_daily_job("broken_job", broken)
        ctx.daily_jobs.now = lambda: clock["now"]
        ctx.daily_jobs.state = state  # 명령을 칠 때마다 새 조립 — 실행 기록은 파일처럼 이어진다
        return app

    monkeypatch.setattr("rra.composition.build_api", build_with_jobs)
    assert cli.main(["notify", "run-daily", "--job", "deadlines"]) == cli.EXIT_OK
    assert capsys.readouterr().out.strip() == "[notify run-daily] deadlines: 완료"
    assert len(ran) == 1
    # 같은 날 다시 치면 오늘 이미 돈 일은 건너뛴다(같은 알림·메일이 두 번 나가지 않게)
    assert cli.main(["notify", "run-daily"]) == cli_notify.EXIT_FAILED  # broken_job 은 처음 — 실패
    out = capsys.readouterr().out
    assert "broken_job: 실패" in out and "fixture-secret" not in out
    assert "deadlines: 오늘 이미 돌았습니다" in out and "--force" in out and len(ran) == 1
    assert cli.main(["notify", "run-daily"]) == cli.EXIT_OK  # 둘 다 건너뜀
    out = capsys.readouterr().out
    assert out.count("건너뜀") == 2 and len(ran) == 1
    assert cli.main(["notify", "run-daily", "--job", "deadlines", "--force"]) == cli.EXIT_OK
    assert capsys.readouterr().out.strip() == "[notify run-daily] deadlines: 완료" and len(ran) == 2
    assert cli.main(["notify", "run-daily", "--job", "nope"]) == cli_notify.EXIT_USAGE
    assert "없는 일입니다" in capsys.readouterr().out
    # 백업 시간대에는 손으로도 돌리지 않는다
    clock["now"] = datetime(2026, 12, 19, 3, 0)
    before = len(ran)
    assert cli.main(["notify", "run-daily", "--force"]) == cli_notify.EXIT_USAGE
    assert "돌리지 않는 시간대" in capsys.readouterr().out and len(ran) == before


async def test_run_daily_waits_for_mail_retries():
    from rra.adapters.fake.notify import MemoryAdminInbox, MemoryInbox, MemoryJobState
    from rra.application.services.daily_jobs import DailyJobs
    from rra.application.services.notify_router import NotifyRouter
    from rra.domain.models.notification import Notification
    from rra.domain.rules.notify import MailSetup
    from tests.fakes import FakeMailSender, FakeTaskRunner

    inbox, admin = MemoryInbox(), MemoryAdminInbox()
    mail = FakeMailSender(fail=["connect"])
    router = NotifyRouter(
        inbox=inbox,
        prefs=inbox,
        admin_inbox=admin,
        mail=mail,
        failures=admin,
        tasks=FakeTaskRunner(),
        setup=MailSetup(True, True),
        admin_to="fixture-admin@example.com",
        clock=system.utc_now,
        new_token=system.new_token,
    )
    jobs = DailyJobs(MemoryJobState(), now=lambda: datetime(2026, 12, 19, 9, 0))

    async def job(today):
        await router.notify(
            Notification(id=new_notification_id(), audience="admin", kind="system", title="안내")
        )

    jobs.add("deadlines", job)
    result = await cli_notify.run_daily(jobs, router, None)
    assert result.ran["deadlines"].status == "ok"
    # 메일은 뒤에서 나간다 — 명령은 다시 보내기까지 끝난 뒤에 돌아온다(프로세스가 먼저 끝나지 않게)
    assert mail.attempts == 2 and len(mail.sent) == 1
    assert router.pending == 0 and await router.drain() == 0
