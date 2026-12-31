"""새 모양을 켠 앱이 이미 있는 호를 읽기만 하면 저장된 파일은 한 바이트도 바뀌지 않는다 (ADR 0152).

스위치가 꺼진 앱으로 확정한 주간호·초안인 월간호를 만들고, 같은 자료를 켠 앱으로 연다.
"""

import hashlib
import re

import pytest

from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.compose_ext import periodicals
from rra.composition import build_api
from tests.entrypoints.test_periodicals_api import (
    BASE,
    TODAY,
    admin,
    client_for,
    fixed,
    guest,
    in_shape,
    made,
    ok,
    staff,
)
from tests.entrypoints.test_projects_api import make_settings


def files(tmp_path) -> dict[str, tuple[str, int]]:
    """파일마다 (내용의 지문, 고친 때) — 빈 잠금 파일은 읽을 때도 생긴다."""
    root = tmp_path / "data" / "periodicals"
    return {
        str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.name.endswith(".lock")
    }


def switch(tmp_path, on: bool) -> None:
    path = tmp_path / "config" / "periodicals.yaml"
    text, count = re.subn(*in_shape(on), path.read_text("utf-8"))
    assert count == 1
    path.write_text(text, "utf-8")


@pytest.fixture
async def old(tmp_path, monkeypatch):
    """꺼진 앱이 만든 두 호와, 같은 설정 폴더를 켜고 새로 띄운 앱."""
    store = FilePeriodicalStore(tmp_path / "data" / "periodicals")  # 가짜 모드도 파일에
    monkeypatch.setattr(periodicals, "_store", lambda parts: store)
    settings = make_settings(tmp_path, turn_on=("periodicals", "periodicals.monthly"))
    switch(tmp_path, False)
    app = build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)
    async with client_for(app) as c:
        h = await admin(c)
        week = await fixed(c, h)
        month = await made(c, h, "monthly")
    switch(tmp_path, True)
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY), week, month


async def test_reading_changes_no_byte(tmp_path, old):
    app, week, month = old
    before = files(tmp_path)
    assert any(n.startswith(f"{week['id']}/versions/") for n in before) and len(before) > 8
    paths = [p for p, how in app.openapi()["paths"].items() if p.startswith(BASE) and "get" in how]
    asked = 0
    async with client_for(app) as c, client_for(app) as s, client_for(app) as g:
        await admin(c)
        await staff(s)
        await guest(g)
        for who in (c, s, g):
            ok(await who.get("/healthz"))
            for one in (week, month):
                image = one["cover"].rsplit("/", 1)[-1]
                for path in paths:
                    at = path.replace("{issue_id}", one["id"]).replace("{name}", image)
                    assert "{" not in at, at  # 새 경로가 생기면 여기에도
                    query = "?kind=weekly" if at.endswith("/periods") else ""
                    r = await who.get(at + query)
                    assert r.status_code < 500, at
                    asked += r.status_code == 200
        assert asked > 20
        assert files(tmp_path) == before
        # 글의 모양도 그대로 — 다시 여는 것(같은 기간)은 있는 호를 돌려준다
        for one in (week, month):
            now = ok(await c.get(f"{BASE}/{one['id']}"))
            assert now["layout"] == "" and now["content"] == one["content"]
            assert now["version"] == one["version"] and now["status"] == one["status"]
    assert files(tmp_path) == before


async def test_opening_a_period_again_returns_the_issue_that_is_there(tmp_path, old):
    app, week, month = old
    before = files(tmp_path)
    async with client_for(app) as c:
        h = await admin(c)
        for one in (week, month):
            kind, day = one["id"].split("-")
            day = f"{day}01"[:8]
            body = {"kind": kind, "day": f"{day[:4]}-{day[4:6]}-{day[6:]}"}
            now = ok(await c.post(BASE, headers=h, json=body))
            assert (now["id"], now["version"], now["layout"]) == (one["id"], one["version"], "")
    assert files(tmp_path) == before


async def test_a_published_issue_refuses_every_change(tmp_path, old):
    """확정한 호 — 다시 열기를 누르기 전에는 AI 도 사람도 바꾸지 못한다."""
    app, week, _ = old
    before = files(tmp_path)
    url, at = f"{BASE}/{week['id']}", {"base_version": week["version"]}
    async with client_for(app) as c:
        h = await admin(c)
        for step in ("find", "write", "topics", "cover", "studies", "study-text", "implied"):
            r = await c.post(f"{url}/ai/{step}", headers=h, json={})
            assert r.status_code in (409, 422), (step, r.text)
        for what, body in (
            ("content", {"content": week["content"]}),
            ("cover", {"title": "다른 제목"}),
            ("layout", {"layout": "fields6"}),
            ("picks", {"picks": []}),
        ):
            r = await c.put(f"{url}/{what}", headers=h, json={**at, **body})
            assert r.status_code in (409, 422), (what, r.text)
    assert files(tmp_path) == before
