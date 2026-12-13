"""공용 계정 하루 AI 호출 상한 (ADR 0069) — 닿으면 공용 계정의 AI 요청만 429, 사번은 그대로."""

import logging
import re

import pytest

from rra.adapters.llm.daily_budget import FileDailyBudget
from rra.domain.rules import guest_cap
from tests.entrypoints.test_api_login import GUEST, SLOTS, STAFF_A, build, client_for, login


def capped(tmp_path, limit):
    """운영 조립처럼 인증 안쪽에 상한 미들웨어를 둔 앱 + 그 카운터."""
    budget = FileDailyBudget(tmp_path / "guest_ai_calls.json", limit)
    app, _, _ = build(guest_ai_budget=budget)
    return app, budget


async def test_guest_is_refused_at_the_cap_but_staff_keeps_working(tmp_path, caplog):
    app, budget = capped(tmp_path, limit=2)
    with caplog.at_level(logging.WARNING, logger="rra.api.auth"):
        async with client_for(app) as c:
            csrf = await login(c, kind="guest", id=GUEST[0], password=GUEST[1])
            for _ in range(2):
                assert (await c.post("/v1/precheck", json=SLOTS, headers=csrf)).status_code == 200
            assert budget.exhausted()
            for _ in range(2):
                r = await c.post("/v1/precheck", json=SLOTS, headers=csrf)
                assert r.status_code == 429 and r.json()["detail"] == guest_cap.CAP_MESSAGE
                assert r.headers["content-type"].startswith("application/problem+json")
            # 읽기·저장은 계속 된다
            assert (await c.get("/v1/session")).status_code == 200
            assert (await c.get("/v1/runs")).status_code == 200
        async with client_for(app) as c:
            csrf = await login(c, kind="staff", staff_no=STAFF_A)
            assert (await c.post("/v1/precheck", json=SLOTS, headers=csrf)).status_code == 200
    hits = [r.getMessage() for r in caplog.records if "api.guest.ai_cap" in r.getMessage()]
    assert hits == ["api.guest.ai_cap reached limit=2"]  # 하루에 한 번만
    assert GUEST[0] not in "".join(hits)


async def test_staff_and_admin_calls_never_spend_the_guest_counter(tmp_path):
    app, budget = capped(tmp_path, limit=5)
    async with client_for(app) as c:
        csrf = await login(c, kind="staff", staff_no=STAFF_A)
        for _ in range(3):
            assert (await c.post("/v1/precheck", json=SLOTS, headers=csrf)).status_code == 200
    assert budget.remaining() == 5


def test_every_post_route_is_classified_as_ai_or_plain():
    """새 POST 경로를 만들면 guest_cap 의 두 표 중 한 곳에 넣어야 한다 — 빠지면 여기서 잡힌다."""
    app, _, _ = build()
    posts = [p for p, ops in app.openapi()["paths"].items() if "post" in ops]
    assert len(posts) > 40
    unknown, both = [], []
    for template in posts:
        path = re.sub(r"\{[^}]+\}", "x1", template)
        ai, plain = guest_cap.is_ai_call("POST", path), guest_cap.is_plain_post(path)
        if not ai and not plain:
            unknown.append(template)
        if ai and plain:
            both.append(template)
    assert unknown == [] and both == []


@pytest.mark.parametrize(("limit", "expected"), [(1, "capped"), (9, "ok")])
async def test_healthz_reports_guest_ai_as_enum(tmp_path, limit, expected):
    budget = FileDailyBudget(tmp_path / "guest_ai_calls.json", limit)
    budget.try_spend()
    app, _, _ = build(guest_ai_budget=budget)
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["guest_ai"] == expected


async def test_count_only_counter_never_refuses_and_logs_usage(tmp_path, caplog, monkeypatch):
    """상한 0(ADR 0070): 공용 계정의 AI 요청을 막지 않고 세기만 한다 — /healthz 는 늘 ok,
    정한 횟수마다 사용량 로그 한 줄(숫자만)."""
    monkeypatch.setattr(guest_cap, "USAGE_LOG_EVERY", 2)
    budget = FileDailyBudget(tmp_path / "guest_ai_calls.json", 0, count_only=True)
    app, _, _ = build(guest_ai_budget=budget)
    with caplog.at_level(logging.INFO, logger="rra.api.auth"):
        async with client_for(app) as c:
            csrf = await login(c, kind="guest", id=GUEST[0], password=GUEST[1])
            for _ in range(5):
                assert (await c.post("/v1/precheck", json=SLOTS, headers=csrf)).status_code == 200
            assert (await c.get("/healthz")).json()["guest_ai"] == "ok"
        async with client_for(app) as c:  # 사번 호출은 세지 않는다
            csrf = await login(c, kind="staff", staff_no=STAFF_A)
            assert (await c.post("/v1/precheck", json=SLOTS, headers=csrf)).status_code == 200
    assert budget.used() == 5 and not budget.exhausted()
    lines = [r.getMessage() for r in caplog.records if "api.guest.ai_usage" in r.getMessage()]
    assert lines == ["api.guest.ai_usage count=2", "api.guest.ai_usage count=4"]
    assert not [r for r in caplog.records if "api.guest.ai_cap" in r.getMessage()]


async def test_healthz_usage_is_numbers_only_and_optional(tmp_path):
    app, _, _ = build()
    async with client_for(app) as c:
        assert "usage" not in (await c.get("/healthz")).json()  # 읽는 함수가 없으면 칸도 없다
    app, _, _ = build(usage=lambda: {"guest_ai_calls": 7, "gemini_calls": 31})
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["usage"] == {
            "guest_ai_calls": 7,
            "gemini_calls": 31,
        }

    def broken():
        raise OSError("disk")

    app, _, _ = build(usage=broken)
    async with client_for(app) as c:
        body = (await c.get("/healthz")).json()
        assert body["status"] == "ok" and "usage" not in body
