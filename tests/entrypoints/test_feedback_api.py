"""오류·건의 REST (ADR 0098) — 가짜 모드 build_api. 메일은 가짜(실제로 나가지 않는다),
글·주소는 지어낸 것."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from tests.entrypoints.test_api import AUTH
from tests.entrypoints.test_notifications_api import SMTP_ENV, owner_key
from tests.entrypoints.test_projects_api import client_for, guest, make_app, make_settings, staff

STAFF_NO = "E2E-0001"  # tests.entrypoints.test_projects_api.staff 의 기본 사번(지어낸 것)
RUN_PATH = "/runs/20261219103000-ab12cd34/draft"
BODY = {
    "kind": "bug",
    "text": "초안 화면에서 저장 단추가 눌리지 않습니다.",
    "path": f"{RUN_PATH}?tab=evidence",
    "screen": "③ 초안 보기",
}


@pytest.fixture(autouse=True)
def no_mail_env(monkeypatch):
    for name in SMTP_ENV:
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(f"RRA_{name}", raising=False)


def mail_on(monkeypatch):
    for name, value in SMTP_ENV.items():
        monkeypatch.setenv(name, value)


class Clock:
    """접수 창구의 시계 — 접수 간격(10초)을 넘기려고 앞으로 돌린다."""

    def __init__(self):
        self.now = datetime.now(UTC)

    def __call__(self) -> str:
        return self.now.isoformat()

    def tick(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def desk_clock(app) -> Clock:
    clock = Clock()
    app.state.api_context.services["feedback"].clock = clock
    return clock


async def test_staff_report_is_stored_listed_and_mailed_without_staff_number(tmp_path, monkeypatch):
    mail_on(monkeypatch)
    app = make_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as s, client_for(app) as a:
        hs = await staff(s, STAFF_NO)
        me = await owner_key(app, s, hs)
        r = await s.post("/v1/feedback", headers=hs, json=BODY)
        assert r.status_code == 201, r.text
        fid = r.json()["id"]
        assert set(r.json()) == {"id"} and fid.startswith("f-")

        await ctx.notifier.drain()
        [mail] = ctx.notifier.mail.sent
        assert mail["to"] == SMTP_ENV["FEEDBACK_EMAIL_TO"]
        assert mail["subject"] == "[Research Studio] 오류 또는 건의 — ③ 초안 보기"
        for line in (
            "종류: 오류",
            "화면: ③ 초안 보기",
            "위치: /runs/:id/draft",
            "계정: 직원",
            BODY["text"],
        ):
            assert line in mail["body"]
        assert "앱 버전: " in mail["body"] and "시각: " in mail["body"]
        [inbox] = ctx.notifier.admin_inbox.items("admin")
        assert (inbox.kind, inbox.link, inbox.title) == (
            "feedback",
            "/admin?tab=feedback",
            "오류 접수 — ③ 초안 보기",
        )

        listed = await a.get("/v1/admin/feedback", headers=AUTH)
        [row] = listed.json()["items"]
        assert row == {
            "id": fid,
            "kind": "bug",
            "kind_label": "오류",
            "text": BODY["text"],
            "screen": "③ 초안 보기",
            "path": "/runs/:id/draft",
            "account_kind": "staff",
            "account_label": "직원",
            "created_at": row["created_at"],
            "app_version": ctx.services["feedback"].version,
            "status": "new",
            "status_label": "새 접수",
        }
        assert datetime.fromisoformat(row["created_at"]).tzinfo is not None
        assert listed.json()["counts"] == {"new": 1, "seen": 0, "done": 0, "total": 1}
        overview = await a.get("/v1/admin/overview", headers=AUTH)

        stored = json.dumps([x.model_dump() for x in ctx.services["feedback"].store.items()])
        for text in (r.text, listed.text, overview.text, mail["subject"], mail["body"]):
            assert STAFF_NO not in text and me not in text and "owner" not in text
            assert "20261219103000-ab12cd34" not in text and "evidence" not in text
        assert STAFF_NO not in stored  # 저장값에도 사번은 없다(소유자 키는 가명만)


async def test_guest_can_report_and_status_changes(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as g, client_for(app) as a:
        hg = await guest(g)
        r = await g.post(
            "/v1/feedback",
            headers=hg,
            json={**BODY, "kind": "idea", "path": "/", "screen": "연구작업실"},
        )
        assert r.status_code == 201
        fid = r.json()["id"]
        [row] = (await a.get("/v1/admin/feedback", headers=AUTH)).json()["items"]
        assert (row["account_label"], row["kind_label"], row["path"]) == ("공용 계정", "건의", "/")
        r = await a.post(f"/v1/admin/feedback/{fid}/status", headers=AUTH, json={"status": "done"})
        assert r.status_code == 200 and r.json()["status_label"] == "처리함"
        assert (await a.get("/v1/admin/feedback?status=new", headers=AUTH)).json()["items"] == []
        assert (
            len((await a.get("/v1/admin/feedback?status=done", headers=AUTH)).json()["items"]) == 1
        )
        for bad in ({"status": "new"}, {"status": "x"}, {}):
            r = await a.post(f"/v1/admin/feedback/{fid}/status", headers=AUTH, json=bad)
            assert r.status_code == 422
        r = await a.post(
            "/v1/admin/feedback/f-0000000000000000/status", headers=AUTH, json={"status": "seen"}
        )
        assert r.status_code == 404
        r = await a.post("/v1/admin/feedback/..%2Fx/status", headers=AUTH, json={"status": "seen"})
        assert r.status_code == 404


async def test_no_mail_settings_still_accepts(tmp_path):
    app = make_app(tmp_path)
    ctx = app.state.api_context
    async with client_for(app) as s:
        hs = await staff(s)
        r = await s.post("/v1/feedback", headers=hs, json=BODY)
        assert r.status_code == 201
        await ctx.notifier.drain()
        assert ctx.notifier.mail.sent == []
        assert len(ctx.notifier.admin_inbox.items("admin")) == 1  # 알림함에는 남는다


async def test_mail_failure_keeps_the_report_records_and_retries_once(tmp_path, monkeypatch):
    from tests.fakes import FakeMailSender

    mail_on(monkeypatch)
    app = make_app(tmp_path)
    ctx = app.state.api_context
    ctx.notifier.mail = FakeMailSender(fail=["auth"])
    ctx.notifier.settings = ctx.notifier.settings.model_copy(update={"retry_delay_seconds": 0})
    async with client_for(app) as s, client_for(app) as a:
        hs = await staff(s)
        r = await s.post("/v1/feedback", headers=hs, json=BODY)
        assert r.status_code == 201
        await ctx.notifier.drain()
        assert ctx.notifier.mail.attempts == 2  # 처음 + 한 번 다시
        assert len(ctx.notifier.mail.sent) == 1
        failures = (await a.get("/v1/admin/overview", headers=AUTH)).json()["mail_failures"]
        assert failures["count"] == 1 and failures["recent"][0]["kind_label"] == "오류·건의"
        assert len((await a.get("/v1/admin/feedback", headers=AUTH)).json()["items"]) == 1

    app2 = make_app(tmp_path / "always")
    ctx2 = app2.state.api_context
    ctx2.notifier.mail = FakeMailSender(fail=["timeout", "timeout"])
    ctx2.notifier.settings = ctx2.notifier.settings.model_copy(update={"retry_delay_seconds": 0})
    async with client_for(app2) as s:
        hs = await staff(s)
        assert (await s.post("/v1/feedback", headers=hs, json=BODY)).status_code == 201
        await ctx2.notifier.drain()
        assert ctx2.notifier.mail.attempts == 2 and ctx2.notifier.mail.sent == []
        assert ctx2.notifier.admin_inbox.count() == 2  # 실패 기록 두 줄(처음·다시)


async def test_two_reports_within_a_minute_make_one_mail(tmp_path, monkeypatch):
    mail_on(monkeypatch)
    app = make_app(tmp_path)
    ctx = app.state.api_context
    clock = desk_clock(app)
    async with client_for(app) as s, client_for(app) as g, client_for(app) as a:
        hs, hg = await staff(s), await guest(g)
        assert (await s.post("/v1/feedback", headers=hs, json=BODY)).status_code == 201
        too_soon = await s.post("/v1/feedback", headers=hs, json=BODY)  # 접수 간격(10초) 안
        assert too_soon.status_code == 429 and too_soon.headers["Retry-After"] == "10"
        assert "잠시 뒤" in too_soon.json()["detail"]
        clock.tick(15)
        assert (
            await s.post("/v1/feedback", headers=hs, json={**BODY, "kind": "idea"})
        ).status_code == 201
        assert (await g.post("/v1/feedback", headers=hg, json=BODY)).status_code == 201  # 다른 사람
        await ctx.notifier.drain()
        assert len((await a.get("/v1/admin/feedback", headers=AUTH)).json()["items"]) == 3
        assert len(ctx.notifier.admin_inbox.items("admin")) == 3
        assert len(ctx.notifier.mail.sent) == 2  # 같은 사람의 두 번째는 1분 안이라 메일 없음


async def test_guest_sessions_do_not_block_each_other(tmp_path):
    """공용 계정을 여럿이 쓸 때 — 세션마다 접수 간격을 따로 센다(세션 원문은 저장하지 않는다)."""
    app = make_app(tmp_path)
    svc = app.state.api_context.services["feedback"]
    async with client_for(app) as one, client_for(app) as two:
        h1, h2 = await guest(one), await guest(two)
        assert (await one.post("/v1/feedback", headers=h1, json=BODY)).status_code == 201
        assert (await two.post("/v1/feedback", headers=h2, json=BODY)).status_code == 201
        again = await one.post("/v1/feedback", headers=h1, json=BODY)
        assert again.status_code == 429 and "방금 보낸" in again.json()["detail"]
        cookies = {c.value for c in one.cookies.jar} | {c.value for c in two.cookies.jar}
        stored = json.dumps([r.model_dump() for r in svc.store.items()])
        for cookie in cookies:
            assert cookie not in stored
        listed = (await one.get("/v1/admin/feedback", headers=AUTH)).text
        assert "intake" not in listed and "#" not in json.dumps(
            [r["path"] for r in json.loads(listed)["items"]]
        )


async def test_input_rules_and_daily_cap(tmp_path):
    app = make_app(tmp_path)
    clock = desk_clock(app)
    svc = app.state.api_context.services["feedback"]
    svc.settings = svc.settings.model_copy(update={"per_day": 2})
    async with client_for(app) as s:
        hs = await staff(s)
        for body, word in (
            ({**BODY, "text": "   "}, "내용을 적어"),
            ({**BODY, "text": "가" * 2001}, "너무 깁니다"),
            ({**BODY, "kind": "other"}, "가운데 하나"),
        ):
            r = await s.post("/v1/feedback", headers=hs, json=body)
            assert r.status_code == 422 and word in r.json()["detail"], r.text
        assert (
            await s.post("/v1/feedback", headers=hs, json={**BODY, "extra": 1})
        ).status_code == 422
        for _ in range(2):
            assert (await s.post("/v1/feedback", headers=hs, json=BODY)).status_code == 201
            clock.tick(11)
        r = await s.post("/v1/feedback", headers=hs, json=BODY)
        assert (
            r.status_code == 429
            and "한 시간쯤" in r.json()["detail"]
            and r.headers["Retry-After"] == "3600"
        )


async def test_auto_screen_info_never_carries_proposal_title_or_number(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as s, client_for(app) as a:
        hs = await staff(s)
        r = await s.post(
            "/v1/feedback",
            headers=hs,
            json={
                **BODY,
                "screen": "20261219103000-ab12cd34 ③ 초안\n보기",
                "path": "/projects/p-0123456789ab/x?d=d-0123456789ab",
            },
        )
        assert r.status_code == 201
        [row] = (await a.get("/v1/admin/feedback", headers=AUTH)).json()["items"]
        assert row["screen"] == "③ 초안 보기" and row["path"] == "/projects/:id/x"
        assert "0123456789ab" not in json.dumps(row)


async def test_permissions(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as s, client_for(app) as g, client_for(app) as nobody:
        hs, hg = await staff(s), await guest(g)
        assert (await nobody.post("/v1/feedback", json=BODY)).status_code == 401
        assert (await nobody.get("/v1/admin/feedback")).status_code == 401
        for client, headers in ((s, hs), (g, hg)):
            for method, url, body in (
                ("GET", "/v1/admin/feedback", None),
                ("GET", "/v1/admin/feedback/summary", None),
                ("POST", "/v1/admin/feedback/f-0000000000000000/status", {"status": "seen"}),
            ):
                r = await client.request(method, url, headers=headers, json=body)
                assert r.status_code == 403 and "관리자" in r.json()["detail"], (method, url)
        # 관리자 토큰도 접수할 수 있다(계정 종류 "관리자")
        assert (await nobody.post("/v1/feedback", headers=AUTH, json=BODY)).status_code == 201
        [row] = (await nobody.get("/v1/admin/feedback", headers=AUTH)).json()["items"]
        assert row["account_label"] == "관리자"


async def test_summary_counts_by_period(tmp_path):
    app = make_app(tmp_path)
    clock = desk_clock(app)
    svc = app.state.api_context.services["feedback"]
    async with client_for(app) as s:
        hs = await staff(s)
        await s.post("/v1/feedback", headers=hs, json=BODY)
        clock.tick(30)
        await s.post("/v1/feedback", headers=hs, json={**BODY, "kind": "idea"})
        r = await s.get("/v1/admin/feedback/summary", headers=AUTH)
        assert r.json() == {"bug": 1, "idea": 1}
        assert await svc.count() == {"bug": 1, "idea": 1}
        r = await s.get(
            "/v1/admin/feedback/summary?since=2000-01-01&until=2000-12-31", headers=AUTH
        )
        assert r.json() == {"bug": 0, "idea": 0}
        r = await s.get(
            "/v1/admin/feedback/summary?since=2026-12-31&until=2026-01-01", headers=AUTH
        )
        assert r.status_code == 422
        assert (
            await s.get("/v1/admin/feedback/summary?since=어제", headers=AUTH)
        ).status_code == 422


async def test_alive_when_project_folder_is_off(tmp_path):
    app = make_app(tmp_path, projects_yaml="enabled: false\n")
    async with client_for(app) as s:
        features = (await s.get("/healthz")).json()["features"]
        assert features["projects"] is False and features["feedback"] is True
        hs = await staff(s)
        assert (await s.post("/v1/feedback", headers=hs, json=BODY)).status_code == 201
        assert len((await s.get("/v1/admin/feedback", headers=AUTH)).json()["items"]) == 1


async def test_switch_off_hides_everything(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    path = settings.config_dir / "feedback.yaml"
    path.write_text(path.read_text("utf-8").replace("enabled: true", "enabled: false", 1), "utf-8")
    app = build_api(settings)
    async with client_for(app) as s:
        assert (await s.get("/healthz")).json()["features"]["feedback"] is False
        hs = await staff(s)
        for method, url in (
            ("POST", "/v1/feedback"),
            ("GET", "/v1/admin/feedback"),
            ("GET", "/v1/admin/feedback/summary"),
            ("POST", "/v1/admin/feedback/f-0000000000000000/status"),
        ):
            r = await s.request(method, url, headers={**hs, **AUTH}, json=BODY)
            assert r.status_code == 404, (method, url)
        assert (await s.get("/v1/admin/overview", headers=AUTH)).status_code == 200


def test_unknown_setting_key_stops_startup(tmp_path):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    (settings.config_dir / "feedback.yaml").write_text("enabled: true\ntypo: 1\n", "utf-8")
    with pytest.raises(ValueError, match="모르는 키"):
        build_api(settings)
