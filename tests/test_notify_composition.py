"""알림 조립·설정 (ADR 0093) — `.env` 이름, 빈 값, 실제 모드의 갈래 구현. 값은 모두 지어낸 것."""

from __future__ import annotations

import logging
import stat

import pytest

from rra.settings import Settings
from tests.entrypoints.test_notifications_api import SMTP_ENV
from tests.entrypoints.test_projects_api import make_settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


def real_settings(tmp_path) -> Settings:
    """가짜 모드가 아닌 설정 — 알림 조립만 본다(API 는 띄우지 않는다)."""
    made = make_settings(tmp_path)
    return Settings(
        _env_file=None,
        config_dir=made.config_dir,
        data_dir=tmp_path / "data",
        runs_dir=tmp_path / "runs",
    )


def test_mail_settings_are_read_without_the_prefix_and_hidden(monkeypatch):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, f"  {value} ")
    settings = Settings(_env_file=None)
    assert settings.smtp_host.get_secret_value() == SMTP_ENV["SMTP_HOST"]
    assert settings.smtp_port == "587"
    assert settings.smtp_password.get_secret_value() == SMTP_ENV["SMTP_PASSWORD"]
    assert settings.feedback_email_to.get_secret_value() == SMTP_ENV["FEEDBACK_EMAIL_TO"]
    # 여섯 값 가운데 어느 것도 설정을 찍은 글(repr·str·dump·JSON)에 나오지 않는다
    shown = repr(settings) + str(settings) + str(settings.model_dump()) + settings.model_dump_json()
    odd = dict(SMTP_ENV, SMTP_PORT="58725")  # 포트는 다른 숫자와 헷갈리지 않는 값으로 따로 본다
    monkeypatch.setenv("SMTP_PORT", odd["SMTP_PORT"])
    port_shown = repr(Settings(_env_file=None))
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "FEEDBACK_EMAIL_TO"):
        assert SMTP_ENV[name] not in shown, name
        assert SMTP_ENV[name] not in port_shown, name


def test_blank_values_mean_unset_and_env_example_copied_as_is_still_boots(tmp_path, monkeypatch):
    from pathlib import Path

    for name in SMTP_ENV:
        monkeypatch.setenv(name, "")
    settings = Settings(_env_file=None)
    assert settings.smtp_host is None and settings.smtp_port is None
    assert settings.smtp_password is None and settings.feedback_email_to is None
    for name in SMTP_ENV:
        monkeypatch.delenv(name)
    # `.env.example` 에는 이름만 있다(값 없음) — 그대로 복사해도 앱이 뜬다
    example = Path(__file__).resolve().parents[1] / ".env.example"
    lines = example.read_text(encoding="utf-8").splitlines()
    for name in SMTP_ENV:
        [line] = [text for text in lines if text.startswith(f"{name}=")]
        assert line.split("=", 1)[1].split("#")[0].strip() == "", name
    env = tmp_path / ".env"
    env.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
    copied = Settings(_env_file=env)
    assert copied.smtp_host is None and copied.smtp_port is None and copied.smtp_from is None


@pytest.mark.parametrize("port", ["abc", "58 7", "587;", "-1", "0", "70000", "５８７"])
def test_a_bad_port_does_not_stop_the_app_it_is_listed_by_name(tmp_path, monkeypatch, port):
    """오타 하나로 API·명령이 통째로 멈추면 안 된다 — 메일만 건너뛰고 이름을 알려 준다."""
    from rra.adapters.notify import NoMailSender
    from rra.composition import build_mail_setup, build_notifier
    from rra.domain.rules.notify import missing_mail_settings

    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("SMTP_PORT", port)
    settings = real_settings(tmp_path)
    setup = build_mail_setup(settings)
    assert not setup.ready and missing_mail_settings(setup) == ["SMTP_PORT"]
    assert isinstance(build_notifier(settings).mail, NoMailSender)


def test_prefixed_names_also_work(monkeypatch):
    monkeypatch.setenv("RRA_SMTP_HOST", "smtp.fixture.example.com")
    assert Settings(_env_file=None).smtp_host.get_secret_value() == "smtp.fixture.example.com"


def test_real_mode_without_settings_sends_no_mail_and_writes_private_files(tmp_path):
    from rra.adapters.notify import FileAdminInbox, FileInbox, NoMailSender
    from rra.application.services.notify_router import NotifyRouter
    from rra.composition import build_mail_setup, build_notifier
    from rra.domain.rules.notify import MAIL_SETTING_NAMES

    settings = real_settings(tmp_path)
    router = build_notifier(settings)
    assert isinstance(router, NotifyRouter) and not router.mail_ready
    assert isinstance(router.mail, NoMailSender)
    assert isinstance(router.inbox, FileInbox) and isinstance(router.admin_inbox, FileAdminInbox)
    assert router.inbox.root == tmp_path / "data" / "notifications"
    assert build_mail_setup(settings).missing == MAIL_SETTING_NAMES
    assert router.app_url.startswith("https://")  # config/api.yaml public_origin


async def test_real_mode_stores_under_the_data_folder(tmp_path):
    from rra.composition import build_notifier
    from rra.domain.models.notification import Notification

    router = build_notifier(real_settings(tmp_path))
    note = Notification(audience="user", user="staff-0123456789ab", kind="system", title="안내")
    out = await router.notify(note)
    assert [(d.channel, d.status, d.reason) for d in out] == [
        ("inapp", "sent", ""),
        ("mail", "skipped", "mail_not_ready"),
    ]
    path = tmp_path / "data" / "notifications" / "staff-0123456789ab" / "inbox.jsonl"
    assert path.is_file() and stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_real_mode_with_settings_builds_the_smtp_sender_without_leaking(
    tmp_path, monkeypatch, caplog
):
    from rra.adapters.notify import SmtpMailSender
    from rra.composition import build_mail_setup, build_notifier, build_notify_status

    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    settings = real_settings(tmp_path)
    with caplog.at_level(logging.DEBUG):
        router = build_notifier(settings)
        status = build_notify_status(settings)
    assert isinstance(router.mail, SmtpMailSender) and router.mail_ready  # 연결은 보낼 때만 한다
    assert build_mail_setup(settings).admin_ready
    assert status["mail_ready"] and status["missing"] == [] and status["jobs"] == {}
    shown = caplog.text + repr(router.mail) + repr(status) + repr(vars(router.setup))
    for value in SMTP_ENV.values():
        assert value not in shown


def test_switch_off_gives_the_silent_notifier_and_no_periodic_check(tmp_path):
    from rra.adapters.notify import NoNotifier
    from rra.composition import build_daily_jobs, build_notification_center, build_notifier

    settings = real_settings(tmp_path)
    on = build_daily_jobs(settings)
    assert on.periodic and on.settings.run_at == "08:00"  # 실제 모드·알림 켜짐 → 주기 확인
    fake = make_settings(tmp_path / "fake")
    assert not build_daily_jobs(fake).periodic  # 가짜 모드는 켜지 않는다
    path = settings.config_dir / "notify.yaml"
    path.write_text(path.read_text().replace("enabled: true", "enabled: false", 1), "utf-8")
    off = build_notifier(settings)
    assert isinstance(off, NoNotifier) and build_notification_center(off) is None
    assert not build_daily_jobs(settings).periodic
