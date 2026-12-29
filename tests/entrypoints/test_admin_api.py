"""관리자 화면 틀 REST (ADR 0093) — 가짜 모드. 관리자 토큰만, 값은 새지 않는다."""

from __future__ import annotations

import json
import re

import pytest

from rra.domain.models.notification import MailNote, Notification
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_notifications_api import ADDRESS, SMTP_ENV, owner_key
from tests.entrypoints.test_projects_api import client_for, guest, make_app, make_settings, staff
from tests.ids import new_notification_id

NAMES = list(SMTP_ENV)


@pytest.fixture(autouse=True)
def no_mail_env(monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


def admin_note(title="오류 또는 건의 — 초안 화면", actor="staff-0123456789ab") -> Notification:
    return Notification(
        id=new_notification_id(),
        audience="admin",
        kind="feedback",
        title=title,
        link="/admin",
        actor=actor,
        mail=MailNote(subject="[Research Studio] 오류 또는 건의 — 초안 화면", lines=["시험 내용"]),
    )


async def test_only_the_admin_token_opens_the_admin_routes(tmp_path):
    app = make_app(tmp_path, core_only=True)
    async with client_for(app) as s, client_for(app) as g, client_for(app) as nobody:
        hs, hg = await staff(s), await guest(g)
        for client, headers in ((s, hs), (g, hg)):
            for method, url in (
                ("GET", "/v1/admin/overview"),
                ("POST", "/v1/admin/notifications/read-all"),
                ("POST", "/v1/admin/notifications/n-0123456789abcdef/read"),
                ("POST", "/v1/admin/notifications/test"),
            ):
                r = await client.request(method, url, headers=headers)
                assert r.status_code == 403 and "관리자" in r.json()["detail"], (method, url)
        assert (await nobody.get("/v1/admin/overview")).status_code == 401
        assert (await s.get("/v1/admin/overview", headers=AUTH)).status_code == 200
        assert app.state.api_context.notifier.admin_inbox.items("admin") == []  # 아무것도 안 감


async def test_overview_says_mail_settings_needed_with_names_only(tmp_path):
    app = make_app(tmp_path, core_only=True)
    async with client_for(app) as c:
        body = (await c.get("/v1/admin/overview", headers=AUTH)).json()
        assert body["mail"] == {"ready": False, "admin_ready": False, "missing": NAMES}
        assert body["notifications"] == {"enabled": True, "items": [], "unread": 0, "total": 0}
        assert body["mail_failures"] == {"count": 0, "recent": []}
        assert body["daily_jobs"] == []
        assert (await c.get("/healthz")).json()["notify"] == {"mail": False}


async def test_overview_never_leaks_setting_values(tmp_path, monkeypatch):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("FEEDBACK_EMAIL_TO")
    monkeypatch.setenv("SMTP_FROM", "이름 <fixture-sender@example.com>")  # 꼴이 틀림
    app = make_app(tmp_path, core_only=True)
    ctx = app.state.api_context
    async with client_for(app) as c, client_for(app) as s:
        hs = await staff(s)
        me = await owner_key(app, s, hs)
        await s.put("/v1/notifications/prefs", headers=hs, json={"email": ADDRESS})
        await ctx.notifier.notify(admin_note(actor=me))
        r = await c.get("/v1/admin/overview", headers=AUTH)
        body = r.json()
        assert body["mail"] == {
            "ready": False,
            "admin_ready": False,
            "missing": ["SMTP_FROM", "FEEDBACK_EMAIL_TO"],
        }
        for value in (*SMTP_ENV.values(), "fixture-sender", ADDRESS, me, "E2E-0001"):
            # 낱말 단위로 — 짧은 값("587")이 시각·해시 안에 우연히 드는 것은 새는 것이 아니다
            assert not re.search(rf"(?<![\w.-]){re.escape(value)}(?![\w.-])", r.text), value
        assert [i["title"] for i in body["notifications"]["items"]] == [admin_note().title]
        assert "actor" not in json.dumps(body) and "user" not in body["notifications"]["items"][0]


async def test_admin_inbox_read_marks_and_mail_to_the_admin_address(tmp_path, monkeypatch):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = make_app(tmp_path, core_only=True)
    ctx = app.state.api_context
    first, second = admin_note("건의 1"), admin_note("건의 2", actor="guest-e2e")
    out = await ctx.notifier.notify(first)
    assert [(d.channel, d.status) for d in out] == [("admin", "sent"), ("mail", "queued")]
    await ctx.notifier.notify(second)
    await ctx.notifier.drain()
    assert [m["to"] for m in ctx.notifier.mail.sent] == [SMTP_ENV["FEEDBACK_EMAIL_TO"]] * 2
    async with client_for(app) as c:
        body = (await c.get("/v1/admin/overview", headers=AUTH)).json()
        assert body["mail"] == {"ready": True, "admin_ready": True, "missing": []}
        assert body["notifications"]["unread"] == 2
        assert [i["title"] for i in body["notifications"]["items"]] == ["건의 2", "건의 1"]
        assert body["notifications"]["items"][0]["kind_label"] == "오류·건의"
        r = await c.post(f"/v1/admin/notifications/{first.id}/read", headers=AUTH)
        assert r.json() == {"ok": True, "unread": 1}
        r = await c.post("/v1/admin/notifications/n-0000000000000000/read", headers=AUTH)
        assert r.status_code == 404
        r = await c.post("/v1/admin/notifications/read-all", headers=AUTH)
        assert r.json() == {"marked": 1, "unread": 0}
        # 관리자 알림은 사용자 알림함에 섞이지 않는다
        assert (await c.get("/v1/notifications", headers=AUTH)).json()["items"] == []


async def test_test_notification_reports_what_happened(tmp_path, monkeypatch):
    app = make_app(tmp_path, core_only=True)
    async with client_for(app) as c:
        r = await c.post("/v1/admin/notifications/test", headers=AUTH)
        assert r.json() == {
            "stored": True,
            "mailed": False,
            "message": "메일 설정이 없어 메일은 보내지 않았습니다.",
        }
        body = (await c.get("/v1/admin/overview", headers=AUTH)).json()
        assert body["notifications"]["items"][0]["title"].startswith("시험 알림")

    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = make_app(tmp_path / "second", core_only=True)
    ctx = app.state.api_context
    async with client_for(app) as c:
        r = await c.post("/v1/admin/notifications/test", headers=AUTH)
        assert r.json() == {
            "stored": True,
            "mailed": True,
            "message": "메일을 보내는 중입니다 — 실패하면 아래 메일 실패 기록에 남습니다.",
        }
        await ctx.notifier.drain()
        [mail] = ctx.notifier.mail.sent
        assert mail["subject"] == "[Research Studio] 시험 알림"
        again = (await c.post("/v1/admin/notifications/test", headers=AUTH)).json()
        assert again["stored"] and not again["mailed"] and "1분" in again["message"]
        assert SMTP_ENV["FEEDBACK_EMAIL_TO"] not in r.text


async def test_mail_failures_and_daily_jobs_show_labels_not_codes(tmp_path, monkeypatch):
    from datetime import datetime

    from tests.fakes import FakeMailSender

    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = make_app(tmp_path, core_only=True)
    ctx = app.state.api_context
    ctx.notifier.mail = FakeMailSender(fail=["auth", "timeout"])
    ctx.notifier.settings = ctx.notifier.settings.model_copy(update={"retry_delay_seconds": 0})
    await ctx.notifier.notify(admin_note())
    await ctx.notifier.drain()

    ran: list = []

    async def job(today):
        ran.append(today)

    ctx.add_daily_job("deadlines", job, label="기한 알림")
    with pytest.raises(ValueError, match="겹칩니다"):
        ctx.add_daily_job("deadlines", job)
    assert not ctx.daily_jobs.periodic  # 가짜 모드·시험은 주기 확인을 켜지 않는다
    await ctx.daily_jobs.run_due(datetime(2026, 12, 19, 9, 0))
    assert await ctx.daily_jobs.run_due(datetime(2026, 12, 19, 9, 10)) == {} and len(ran) == 1

    async with client_for(app) as c:
        r = await c.get("/v1/admin/overview", headers=AUTH)
        body = r.json()
        assert body["mail_failures"]["count"] == 2
        assert [f["error_label"] for f in body["mail_failures"]["recent"]] == [
            "메일 서버가 응답하지 않았습니다",
            "메일 서버 로그인에 실패했습니다",
        ]
        assert body["mail_failures"]["recent"][0]["final"] is True
        assert [f["note_label"] for f in body["mail_failures"]["recent"]] == [
            "다시 보냈으나 실패했습니다",
            "잠시 뒤 한 번 다시 보냅니다",
        ]
        assert body["mail_failures"]["recent"][0]["to_admin"] is True
        assert body["daily_jobs"] == [
            {"label": "기한 알림", "date": "2026-12-19", "status_label": "완료"}
        ]
        for code in ('"auth"', '"timeout"', "send_failed", "deadlines"):
            assert code not in r.text


async def test_test_notification_says_so_when_notifications_are_off(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path, core_only=True)
    path = settings.config_dir / "notify.yaml"
    path.write_text(path.read_text().replace("enabled: true", "enabled: false", 1), "utf-8")
    app = build_api(settings)
    async with client_for(app) as c:
        r = await c.post("/v1/admin/notifications/test", headers=AUTH)
        assert r.json() == {
            "stored": False,
            "mailed": False,
            "message": "알림 기능이 꺼져 있습니다. 시험 알림을 보내지 않았습니다.",
        }


async def test_admin_switch_off(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path, core_only=True)
    (settings.config_dir / "admin.yaml").write_text("enabled: false\n", "utf-8")
    app = build_api(settings)
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        assert features["admin"] is False and features["notifications"] is True
        for method, url in (("GET", "/v1/admin/overview"), ("POST", "/v1/admin/anything")):
            assert (await c.request(method, url, headers=AUTH)).status_code == 404
        assert (await c.get("/v1/notifications", headers=AUTH)).status_code == 200
