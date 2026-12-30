"""사용자 내용이 든 응답은 브라우저 캐시에 남지 않고, 로그아웃 응답이 브라우저를 비운다 (ADR 0142).

로그아웃한 뒤에도 그림·한글 파일이 주소만으로 캐시에서 나오지 않게, 등록된 모든 /v1 경로를
라우트 표에서 뽑아 부른다 — 새 경로도 저절로 들어간다."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi import FastAPI, Response
from httpx import ASGITransport, AsyncClient

from rra.adapters.security.middleware import SecurityHeadersMiddleware
from tests.entrypoints.shared_crawl import routes as api_routes
from tests.entrypoints.test_projects_api import client_for, make_app, staff

ENTRYPOINTS = Path(__file__).parents[2] / "src/rra/entrypoints"


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, turn_on=("final_report", "editor.ai"))


async def test_every_api_answer_is_no_store_and_only_logout_clears_the_browser(app):
    routes = [(m, p) for m, p, _ in api_routes(app) if p.startswith("/v1")]
    assert len(routes) > 150
    async with client_for(app) as c:
        headers = await staff(c)
        for method, path in routes:
            if (method, path) == ("DELETE", "/v1/session"):
                continue
            url = re.sub(r"\{[^}]+\}", "none", path)
            r = await c.request(method, url, headers=headers, json={})
            assert r.headers["cache-control"] == "no-store", (method, path, r.status_code)
            assert "clear-site-data" not in r.headers, (method, path)
        refused = await c.delete("/v1/session")  # CSRF 없음 — 로그아웃되지 않았다
        assert refused.status_code == 403 and "clear-site-data" not in refused.headers
        r = await c.delete("/v1/session", headers=headers)
        assert r.status_code == 204
        assert r.headers["clear-site-data"] == '"cache", "storage"'
        expired = await c.delete("/v1/session", headers=headers)
        assert expired.status_code == 401 and "clear-site-data" not in expired.headers
        assert (await c.get("/healthz")).headers["cache-control"] == "no-store"


def test_nothing_outside_v1_carries_what_people_wrote(app):
    """내용을 주는 경로는 /v1 아래에만 — 그 밖은 화면 파일과 상태뿐이다."""
    outside = {r.path for r in app.routes if not r.path.startswith("/v1")}
    assert outside <= {"/healthz", "/", "/{path:path}"}, "새 경로는 /v1 아래에 둔다 (no-store)"


async def test_the_browser_is_cleared_only_by_a_logout_that_worked():
    app = FastAPI()

    @app.api_route("/v1/{path:path}", methods=["GET", "POST", "DELETE"])
    async def answer(path: str, status: int) -> Response:
        return Response(status_code=status)

    app.add_middleware(SecurityHeadersMiddleware)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        for method, path, status in [
            (m, p, s)
            for m in ("GET", "POST", "DELETE")
            for p in ("session", "docs/d-1")
            for s in (200, 204, 401, 403, 500)
        ]:
            r = await c.request(method, f"/v1/{path}?status={status}")
            cleared = "clear-site-data" in r.headers
            assert cleared == ((method, path, status) == ("DELETE", "session", 204))


async def test_a_window_can_ask_whether_the_session_is_still_its_own(app):
    async with client_for(app) as c:
        headers = await staff(c)
        assert (await c.get("/v1/session", headers=headers)).json()["current"] is True
        assert (await c.get("/v1/session", headers={"X-RRA-CSRF": "x"})).json()["current"] is False
        assert (await c.get("/v1/session")).json()["current"] is False


async def test_a_route_cannot_loosen_the_cache_rule():
    """그림·한글 파일·SSE 처럼 라우트가 스스로 적은 값도 덮는다. 화면 파일은 매번 확인만 한다."""
    app = FastAPI()

    @app.get("/{path:path}")
    async def loose(path: str) -> Response:
        return Response(b"x", headers={"cache-control": "private, max-age=3600"})

    app.add_middleware(SecurityHeadersMiddleware)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        assert (await c.get("/v1/figure")).headers.get_list("cache-control") == ["no-store"]
        assert (await c.get("/assets/a.js")).headers["cache-control"] == "no-cache"


def test_no_route_asks_the_browser_to_keep_an_answer():
    loose = [
        str(f.relative_to(ENTRYPOINTS))
        for f in ENTRYPOINTS.rglob("*.py")
        if re.search(r"max-age=[1-9]", f.read_text(encoding="utf-8"))
    ]
    assert loose == []
