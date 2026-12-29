"""알림 REST (ADR 0093) — 가짜 모드. 본인 알림함·알림 설정·권한·스위치. 주소는 지어낸 것."""

from __future__ import annotations

import json
import re

import pytest

from rra.domain.models.notification import Notification
from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_projects_api import client_for, guest, make_app, make_settings, staff
from tests.ids import new_notification_id

ADDRESS = "fixture-not-a-person-01@korail.com"
SMTP_ENV = {
    "SMTP_HOST": "smtp.fixture.example.com",
    "SMTP_PORT": "587",
    "SMTP_USER": "fixture-smtp-user",
    "SMTP_PASSWORD": "fixture-not-a-real-password",
    "SMTP_FROM": "fixture-sender@example.com",
    "FEEDBACK_EMAIL_TO": "fixture-admin@example.com",
}


@pytest.fixture(autouse=True)
def no_mail_env(monkeypatch):
    """이 기계의 환경변수가 시험에 새어 들지 않게 — 메일 설정은 시험이 직접 준다."""
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


async def owner_key(app, c, headers) -> str:
    """로그인한 사람의 소유자 키 — 과제 하나를 만들어 그 소유자를 읽는다."""
    r = await c.post("/v1/projects", headers=headers, json={"title": "소유자 확인용"})
    return app.state.api_context.projects.find_project_owner(r.json()["project"]["id"])


def note(user, title="지어낸 과제 — 착수보고회 7일 전", **over) -> Notification:
    base = dict(audience="user", user=user, kind="deadline", title=title, link="/projects")
    return Notification(**{"id": new_notification_id(), **base, **over})


async def test_my_inbox_lists_newest_first_and_marks_read(tmp_path):
    app = make_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as c:
        h = await staff(c)
        me = await owner_key(app, c, h)
        assert (await c.get("/v1/notifications")).json() == {"items": [], "unread": 0, "total": 0}
        first = note(me, "첫 알림\x07")
        second = note(me, "둘째 알림", kind="share", link="/projects/p-0123456789ab")
        for item in (first, second):
            out = await ctx.notifier.notify(item)
            assert [(d.channel, d.status) for d in out] == [("inapp", "sent"), ("mail", "skipped")]
        body = (await c.get("/v1/notifications")).json()
        assert body["unread"] == 2 and body["total"] == 2
        assert [i["title"] for i in body["items"]] == ["둘째 알림", "첫 알림"]
        assert body["items"][0] == {
            "id": second.id,
            "kind": "share",
            "kind_label": "공유",
            "title": "둘째 알림",
            "link": "/projects/p-0123456789ab",
            "created_at": body["items"][0]["created_at"],
            "read": False,
        }
        assert (await c.get("/v1/notifications?limit=1")).json()["items"][0]["id"] == second.id
        assert (await c.get("/v1/notifications?limit=0")).status_code == 422

        r = await c.post(f"/v1/notifications/{first.id}/read", headers=h)
        assert r.status_code == 200 and r.json() == {"ok": True, "unread": 1}
        assert (await c.post(f"/v1/notifications/{first.id}/read")).status_code == 403  # CSRF
        r = await c.post("/v1/notifications/read-all", headers=h)
        assert r.json() == {"marked": 1, "unread": 0}
        assert all(i["read"] for i in (await c.get("/v1/notifications")).json()["items"])


async def test_another_persons_notification_is_404(tmp_path):
    app = make_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        ha, hb, hg = await staff(a), await staff(b, "E2E-0002"), await guest(g)
        key_a = await owner_key(app, a, ha)
        mine = note(key_a)
        await ctx.notifier.notify(mine)
        for client, headers in ((b, hb), (g, hg)):
            assert (await client.get("/v1/notifications")).json()["items"] == []
            r = await client.post(f"/v1/notifications/{mine.id}/read", headers=headers)
            assert r.status_code == 404 and r.json()["detail"] == "알림을 찾을 수 없습니다."
            assert (await client.post("/v1/notifications/read-all", headers=headers)).json()[
                "marked"
            ] == 0
        # 관리자 토큰도 남의 알림함을 열지 않는다
        assert (await a.get("/v1/notifications", headers=AUTH)).json()["items"] == []
        r = await a.post(f"/v1/notifications/{mine.id}/read", headers=AUTH)
        assert r.status_code == 404
        for bad in ("nope", "n-zzzzzzzzzzzzzzzz", "..%2F..%2Fx"):
            r = await a.post(f"/v1/notifications/{bad}/read", headers=ha)
            assert r.status_code == 404
        assert (await a.get("/v1/notifications")).json()["unread"] == 1  # 그대로


async def test_prefs_take_only_work_mail_from_staff(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as s, client_for(app) as g:
        hs, hg = await staff(s), await guest(g)
        assert (await s.get("/v1/notifications/prefs")).json() == {
            "email": None,
            "mail_off": False,
            "can_mail": True,
            "mail_ready": False,
        }
        r = await s.put(
            "/v1/notifications/prefs", headers=hs, json={"email": f" {ADDRESS.upper()} "}
        )
        assert r.status_code == 200 and r.json()["email"] == ADDRESS  # 정규화해 저장
        for bad in (
            "fixture@example.com",
            "fixture@x.korail.com",
            "fixture@korail.com.evil.kr",
            f"{ADDRESS}\n",
            f"{ADDRESS}, second-fixture@korail.com",
            f"시험 <{ADDRESS}>",
        ):
            r = await s.put("/v1/notifications/prefs", headers=hs, json={"email": bad})
            assert r.status_code == 422, bad
            assert "@korail.com" in r.json()["detail"] and bad.strip() not in r.text
        assert (await s.get("/v1/notifications/prefs")).json()["email"] == ADDRESS
        r = await s.put(
            "/v1/notifications/prefs", headers=hs, json={"email": ADDRESS, "mail_off": True}
        )
        assert r.json()["mail_off"] is True
        r = await s.put("/v1/notifications/prefs", headers=hs, json={"email": None})
        assert r.json() == {"email": None, "mail_off": False, "can_mail": True, "mail_ready": False}
        assert (await s.put("/v1/notifications/prefs", json={"email": ADDRESS})).status_code == 403
        r = await s.put("/v1/notifications/prefs", headers=hs, json={"phone": "010"})
        assert r.status_code == 422  # 모르는 칸 — 문자 알림 같은 것은 없다

        # 공용 계정·관리자 토큰은 주소를 넣을 수 없다
        r = await g.put("/v1/notifications/prefs", headers=hg, json={"email": ADDRESS})
        assert r.status_code == 403 and "사번 계정" in r.json()["detail"]
        r = await g.put("/v1/notifications/prefs", headers=AUTH, json={"email": ADDRESS})
        assert r.status_code == 403
        body = (await g.get("/v1/notifications/prefs")).json()
        assert body == {"email": None, "mail_off": False, "can_mail": False, "mail_ready": False}
        r = await g.put("/v1/notifications/prefs", headers=hg, json={"mail_off": True})
        assert r.status_code == 200 and r.json()["email"] is None


async def test_mail_goes_only_with_settings_address_and_optin(tmp_path, monkeypatch):
    """메일은 뒤에서 나간다 — `await ctx.notifier.drain()` 으로 끝까지 기다린 뒤, 보낸 것을
    `ctx.notifier.mail.sent` 로 본다(가짜 모드는 실제로 보내지 않고 기억만 한다)."""
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = make_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as s, client_for(app) as g:
        hs, hg = await staff(s), await guest(g)
        me, shared = await owner_key(app, s, hs), await owner_key(app, g, hg)
        assert (await s.get("/v1/notifications/prefs")).json()["mail_ready"] is True
        assert (await s.get("/healthz")).json()["notify"] == {"mail": True}
        made_up_title = "지어낸 비밀 과제명 — 시험 문서 제목"

        out = await ctx.notifier.notify(note(me, made_up_title))  # 주소 미등록
        assert (out[1].status, out[1].reason) == ("skipped", "no_address")
        await s.put("/v1/notifications/prefs", headers=hs, json={"email": ADDRESS})
        out = await ctx.notifier.notify(note(me, made_up_title))
        assert (out[1].status, out[1].reason) == ("queued", "")  # 맡겼다 — 요청은 기다리지 않는다
        assert await ctx.notifier.drain() == 1 and ctx.notifier.pending == 0
        out = await ctx.notifier.notify(note(shared, made_up_title))  # 공용 계정
        assert (out[1].status, out[1].reason) == ("skipped", "not_staff")

        [mail] = ctx.notifier.mail.sent
        assert mail["to"] == ADDRESS
        assert mail["subject"] == "[Research Studio] 확인할 것이 있습니다"
        assert mail["body"].splitlines() == ["확인할 것이 있습니다.", "", ctx.notifier.app_url]
        assert "과제명" not in json.dumps(mail, ensure_ascii=False)
        # 받지 않기
        await s.put(
            "/v1/notifications/prefs", headers=hs, json={"email": ADDRESS, "mail_off": True}
        )
        ctx.notifier._last_mail.clear()  # 묶음 제한과 무관하게 본다
        out = await ctx.notifier.notify(note(me))
        assert (out[1].status, out[1].reason) == ("skipped", "mail_off")
        assert len(ctx.notifier.mail.sent) == 1
        assert (await s.get("/v1/notifications")).json()["total"] == 3  # 알림함에는 다 있다


async def test_no_response_carries_addresses_or_setting_values(tmp_path, monkeypatch):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)
    app = make_app(tmp_path)
    async with client_for(app) as s, client_for(app) as other:
        hs = await staff(s)
        await s.put("/v1/notifications/prefs", headers=hs, json={"email": ADDRESS})
        await staff(other, "E2E-0002")
        texts = [
            (await other.get("/v1/notifications/prefs")).text,  # 남의 주소는 보이지 않는다
            (await other.get("/v1/notifications")).text,
            (await other.get("/healthz")).text,
        ]
        for text in texts:
            assert ADDRESS not in text
            for value in SMTP_ENV.values():
                # 숫자뿐인 값(포트)은 커밋 해시 속 숫자와 겹칠 수 있다 — 낱말 단위로 본다
                pattern = rf"(?<![0-9A-Za-z]){re.escape(value)}(?![0-9A-Za-z])"
                assert not re.search(pattern, text), value
        health = (await other.get("/healthz")).json()
        assert health["notify"] == {"mail": True} and "SMTP" not in json.dumps(health)


async def test_alive_when_project_folder_is_off(tmp_path):
    app = make_app(tmp_path, projects_yaml="enabled: false\n")
    ctx = app.state.api_context
    assert ctx.projects is None and {"admin", "notifications"} <= set(ctx.services)
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        # 다른 기능이 늘어도 이 줄을 고치지 않게 — 과제에 기대지 않는 두 기능이 살아 있는지만 본다
        assert features["projects"] is False
        assert features["admin"] is True and features["notifications"] is True
        assert (await c.get("/v1/notifications", headers=AUTH)).status_code == 200
        await ctx.notifier.notify(note("local", "관리자 본인 알림"))
        body = (await c.get("/v1/notifications", headers=AUTH)).json()
        assert [i["title"] for i in body["items"]] == ["관리자 본인 알림"]
        assert (await c.get("/v1/admin/overview", headers=AUTH)).status_code == 200


async def test_switch_off_means_404_and_a_silent_notifier(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    path = settings.config_dir / "notify.yaml"
    path.write_text(path.read_text().replace("enabled: true", "enabled: false", 1), "utf-8")
    app = build_api(settings)
    ctx = app.state.api_context
    assert "notifications" not in ctx.services
    assert await ctx.notifier.notify(note("local")) == []  # 부른 기능은 그대로 돈다
    async with client_for(app) as c:
        health = (await c.get("/healthz")).json()
        assert health["features"]["notifications"] is False and health["features"]["admin"]
        assert health["notify"] == {"mail": False}
        for method, url in (
            ("GET", "/v1/notifications"),
            ("GET", "/v1/notifications/prefs"),
            ("PUT", "/v1/notifications/prefs"),
            ("POST", "/v1/notifications/read-all"),
        ):
            r = await c.request(method, url, headers=AUTH, json={})
            assert r.status_code == 404, (method, url)
        # 관리자 화면은 열린다 — 알림이 꺼져 있다고 알려 준다
        body = (await c.get("/v1/admin/overview", headers=AUTH)).json()
        assert body["notifications"]["enabled"] is False and body["notifications"]["items"] == []


async def test_unknown_key_in_notify_yaml_stops_the_app(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    (settings.config_dir / "notify.yaml").write_text("enabled: true\nsms: true\n", "utf-8")
    with pytest.raises(ValueError, match="모르는 키"):
        build_api(settings)


async def test_new_post_routes_are_plain_posts_for_the_guest_cap(tmp_path):
    from rra.domain.rules import guest_cap

    for path in (
        "/v1/notifications/read-all",
        "/v1/notifications/n-0123456789abcdef/read",
        "/v1/admin/notifications/read-all",
        "/v1/admin/notifications/n-0123456789abcdef/read",
        "/v1/admin/notifications/test",
    ):
        assert guest_cap.is_plain_post(path) and not guest_cap.is_ai_call("POST", path), path
