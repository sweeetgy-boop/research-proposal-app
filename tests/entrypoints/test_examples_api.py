"""예시 과제 REST (ADR 0130) — 가짜 모드 앱. 읽기만 되고, 예시는 앱의 다른 자료에 섞이지 않는다."""

from __future__ import annotations

import hashlib
import json
import shutil

import pytest

from rra.adapters.fake.llm import ScriptedComposeLLM, ScriptedReviewLLM
from rra.adapters.fake.stores import InMemoryDocumentRepository
from tests.entrypoints.test_projects_api import (
    AUTH,
    IDEA,
    client_for,
    guest,
    make_app,
    make_settings,
    staff,
)

EXAMPLE = "/v1/examples/platform-lighting"
MARK = "지어낸 예시"
TOPIC = "승강장 조명"
ADMIN = ("/v1/runs", "/v1/projects", "/v1/admin/usage", "/v1/admin/usage?include_test=true")


def _files(root) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file() and "config" not in p.relative_to(root).parts
    }


def _paths(app) -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in app.routes
        if getattr(route, "path", "").startswith("/v1/examples")
        for method in route.methods - {"HEAD"}
    }


async def test_only_two_reading_paths(tmp_path):
    app = make_app(tmp_path)
    assert _paths(app) == {("GET", "/v1/examples"), ("GET", "/v1/examples/{example_id}")}
    async with client_for(app) as c:
        headers = await staff(c)
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            r = await c.request(method, EXAMPLE, headers=headers)
            assert r.status_code in (404, 405), method


async def test_login_is_needed_and_every_account_can_read(tmp_path):
    app = make_app(tmp_path)
    async with client_for(app) as c:
        for path in ("/v1/examples", EXAMPLE):
            assert (await c.get(path)).status_code == 401
        bodies = [(await c.get(EXAMPLE, headers=AUTH)).json()]
    for login in (staff, guest):
        async with client_for(app) as c:
            await login(c)
            r = await c.get(EXAMPLE)
            assert r.status_code == 200, r.text
            bodies.append(r.json())
    assert bodies[0] == bodies[1] == bodies[2]


async def test_list_and_bundle(tmp_path):
    async with client_for(make_app(tmp_path)) as c:
        await staff(c)
        rows = (await c.get("/v1/examples")).json()["examples"]
        assert [r["id"] for r in rows] == ["platform-lighting"]
        assert "지어낸" in rows[0]["summary"]
        assert MARK in rows[0]["title"] and rows[0]["mark"] == MARK
        labels = ["연구과제 제안서", "타당성 검토서", "연구계획서", "예상 성과(안)"]
        assert [d["label"] for d in rows[0]["documents"]] == labels
        body = (await c.get(EXAMPLE)).json()
        assert [d["label"] for d in body["documents"]] == labels
        assert all(MARK in d["title"] for d in body["documents"])
        assert MARK in body["title"] and "지어낸" in body["notice"]
        for name in ("none", "..%2Fforms", "Platform-lighting"):
            r = await c.get(f"/v1/examples/{name}")
            assert r.status_code == 404 and MARK not in r.text, name


async def test_switch_off(tmp_path):
    settings = make_settings(tmp_path)
    (settings.config_dir / "examples.yaml").write_text("enabled: false\n", encoding="utf-8")
    from rra.composition import build_api

    async with client_for(build_api(settings)) as c:
        assert (await c.get("/healthz")).json()["features"]["examples"] is False
        await staff(c)
        assert (await c.get("/v1/examples")).status_code == 404
        assert (await c.get(EXAMPLE)).status_code == 404


async def test_works_without_the_project_folder(tmp_path):
    raw = "enabled: false\n"
    async with client_for(make_app(tmp_path, projects_yaml=raw)) as c:
        await staff(c)
        assert (await c.get(EXAMPLE)).status_code == 200


async def test_broken_file_only_breaks_the_example(tmp_path, caplog):
    settings = make_settings(tmp_path)
    path = settings.config_dir / "examples" / "platform-lighting" / "proposal.yaml"
    path.write_text(path.read_text("utf-8").replace("[지어낸 예시] ", ""), encoding="utf-8")
    from rra.composition import build_api

    async with client_for(build_api(settings)) as c:
        assert (await c.get("/healthz")).status_code == 200
        await staff(c)
        for url in ("/v1/examples", EXAMPLE):
            r = await c.get(url)
            assert r.status_code == 503
            assert r.json()["detail"].startswith("예시를 불러오지 못했습니다")
            assert "yaml" not in r.text and "title" not in r.json()["detail"]
    assert "examples.unreadable" in caplog.text


@pytest.mark.parametrize(
    "text", ["sections: 2027-02-30", "sections: !!int xx", "sections: " + "[" * 5000, "키: ["]
)
async def test_second_broken_bundle_does_not_hide_the_good_one(tmp_path, text):
    settings = make_settings(tmp_path)
    good = settings.config_dir / "examples" / "platform-lighting"
    broken = good.with_name("a-broken")  # 이름순으로 먼저 읽힌다
    shutil.copytree(good, broken)
    (broken / "proposal.yaml").write_text(text, encoding="utf-8")
    from rra.composition import build_api

    async with client_for(build_api(settings)) as c:
        await staff(c)
        r = await c.get("/v1/examples")
        assert r.status_code == 200, r.text
        assert [e["id"] for e in r.json()["examples"]] == ["platform-lighting"]
        assert (await c.get(EXAMPLE)).status_code == 200
        assert (await c.get("/v1/examples/a-broken")).status_code == 503


# ── 섞이지 않는다 ───────────────────────────────────────────
async def _snapshot(app) -> dict[str, bytes]:
    """예시가 섞이면 달라질 응답 — 내 과제·제안서·기한·공유·알림·자료 검색·자료 현황·사용 실적."""
    out: dict[str, bytes] = {}
    async with client_for(app) as c:
        await staff(c)
        for url in (
            "/v1/projects",
            "/v1/runs",
            "/v1/deadlines",
            "/v1/shares/received",
            "/v1/notifications",
            "/v1/trends",
            f"/v1/search/docs?q={TOPIC}",
        ):
            r = await c.get(url)
            assert r.status_code == 200, (url, r.text)
            out[url] = r.content
    async with client_for(app) as c:
        for url in ADMIN:
            r = await c.get(url, headers=AUTH)
            assert r.status_code == 200, (url, r.text)
            out["admin " + url] = r.content
    return out


async def test_opening_the_example_changes_nothing_else(tmp_path, monkeypatch):
    app = make_app(tmp_path)
    before = await _snapshot(app)
    files = _files(tmp_path)
    asked: list[str] = []

    async def refuse(self, *a, **kw):
        asked.append(type(self).__name__)
        raise AssertionError("예시가 AI 나 검색을 불렀다")

    monkeypatch.setattr(ScriptedComposeLLM, "complete", refuse)
    monkeypatch.setattr(ScriptedReviewLLM, "complete", refuse)
    monkeypatch.setattr(InMemoryDocumentRepository, "hybrid_search", refuse)
    async with client_for(app) as c:
        await staff(c)
        for _ in range(3):
            assert (await c.get("/v1/examples")).status_code == 200
            assert (await c.get(EXAMPLE)).status_code == 200
    assert asked == []
    monkeypatch.undo()
    after = await _snapshot(app)
    assert after == before
    shown = {u: json.dumps(json.loads(b), ensure_ascii=False) for u, b in after.items()}
    assert not [u for u, text in shown.items() if MARK in text]
    now = _files(tmp_path)
    changed = {k for k in now if now[k] != files.get(k)}
    # 로그인이 세션 기록을 남기는 것 말고는 파일이 늘거나 바뀌지 않는다
    assert all(k.startswith("data/auth/") for k in changed), changed
    assert set(files) <= set(now)


async def test_example_is_not_a_similar_project(tmp_path):
    """같은 주제로 유사과제를 확인해도 예시의 과제 이름이 나오지 않는다."""
    idea = {**IDEA, "title_hint": "승강장 조명 밝기 자동 조절 방법 연구", "goal": "조명 전력 절감"}
    async with client_for(make_app(tmp_path)) as c:
        headers = await staff(c)
        assert (await c.get(EXAMPLE)).status_code == 200
        r = await c.post("/v1/precheck", headers=headers, json=idea)
        assert r.status_code == 200, r.text
        assert "지어낸" not in json.dumps(r.json(), ensure_ascii=False)


def test_example_has_no_doc_kind_share_rule_or_backup(tmp_path):
    from rra.compose_ext import examples as compose
    from rra.composition import build_feature_archives
    from rra.domain.rules import shared_view
    from rra.entrypoints.api.ext import examples as routes

    assert "examples" not in build_feature_archives(make_settings(tmp_path))
    assert "examples" not in shared_view.RESPONSES
    assert not hasattr(routes, "DOC_KINDS") and not hasattr(routes, "CAPS")
    assert compose.NEEDS_PROJECTS is False and routes.NEEDS_PROJECTS is False


def test_shelf_holds_only_the_file_library(tmp_path):
    """서비스가 쥔 것은 자료 파일·설정·서식뿐 — 저장소·검색·AI 를 받지 않는다."""
    shelf = make_app(tmp_path).state.api_context.services["examples"]
    assert type(shelf.library).__name__ == "FileExampleLibrary"
    assert set(vars(shelf)) == {"library", "settings", "forms", "_views"}


@pytest.mark.parametrize("suffix", ["", "/platform-lighting"])
def test_example_paths_are_not_ai_calls(suffix):
    from rra.domain.rules import guest_cap

    assert "/ai/" not in f"/v1/examples{suffix}/"
    assert not any(p.startswith("/v1/examples") for p in guest_cap.AI_POST)
