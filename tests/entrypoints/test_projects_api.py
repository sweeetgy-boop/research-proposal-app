"""과제 폴더 REST (ADR 0092) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.

경로 목록·POST 분류, 과제 만들기·고치기·지우기, 제안서의 자동 편입, 작업 문서 저장·버전·한글 파일,
소유자 격리(사번·공용 계정·관리자), CSRF, 본문 상한, 스위치 off, `/healthz features`.
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import asyncio
import io
import re
import shutil
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest
from defusedxml import ElementTree
from pydantic import SecretStr

from rra.adapters.fake.auth import FAKE_GUEST  # 가짜 모드 고정 계정
from rra.domain.rules import guest_cap
from rra.settings import Settings
from tests.entrypoints.test_api import AUTH, TOKEN

ROOT = Path(__file__).parents[2]
TODAY = date(2026, 12, 19)
IDEA = {
    "current_state": "선로 배수 불량으로 노반 침하가 반복됨",
    "root_cause": "배수로 막힘",
    "limitation": "점검 주기가 길다",
    "goal": "배수 개선",
    "title_hint": "선로 배수 개선 연구",
    "acknowledged": True,
}
CONTRACT = {
    ("GET", "/v1/projects"),
    ("POST", "/v1/projects"),
    ("GET", "/v1/projects/{project_id}"),
    ("PATCH", "/v1/projects/{project_id}"),
    ("DELETE", "/v1/projects/{project_id}"),
    ("POST", "/v1/projects/{project_id}/docs"),
    ("GET", "/v1/docs/{doc_id}"),
    ("PUT", "/v1/docs/{doc_id}"),
    ("DELETE", "/v1/docs/{doc_id}"),
    ("GET", "/v1/docs/{doc_id}/versions"),
    ("GET", "/v1/docs/{doc_id}/hwpx"),
    ("GET", "/v1/forms"),
    ("GET", "/v1/runs/{run_id}/project"),
}


# 틀 시험이 켜 두는 기능 — 과제 폴더와 알림·관리자 화면(A3·A4).
# 그 밖의 기능(B·C 단계)은 `core_only=True` 면 끈다.
CORE_FEATURES = frozenset({"projects", "notifications", "admin"})


def feature_names() -> set[str]:
    """조립·경로 확장 모듈 이름(= 기능 이름 = `config/<이름>.yaml`).
    `_` 로 시작하는 모듈은 기능이 아니다."""
    import importlib
    import pkgutil

    names: set[str] = set()
    for package in ("rra.compose_ext", "rra.entrypoints.api.ext"):
        pkg = importlib.import_module(package)
        names |= {i.name for i in pkgutil.iter_modules(pkg.__path__) if not i.name.startswith("_")}
    return names


def make_settings(
    tmp_path,
    *,
    projects_yaml: str | None = None,
    core_only: bool = False,
    turn_on: tuple[str, ...] = (),
    turn_off: tuple[str, ...] = (),
) -> Settings:
    """가짜 모드 설정 사본.

    `core_only=True` 는 틀 시험용 — 과제 폴더·알림·관리자 화면만 켜고 나머지 기능의 `enabled` 를
    끈다(다른 칸은 그대로). 틀 시험이 쓰는 자리 표시 이름(기한·성과·공유 훅)이 실제 기능과 겹치거나
    실제 기능이 기한·칸을 더해도 틀 시험의 기대값이 흔들리지 않게 한다.
    기능의 시험은 기본값(전부 설정대로)을 쓴다. `turn_on`·`turn_off` 는
    저장소의 설정이 어떻든 그 기능을 켜거나 끈다."""
    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    pipeline = config / "pipeline.yaml"  # 재순위 모델 폴더가 있는 기계에서도 모델 없이 돈다
    pipeline.write_text(pipeline.read_text().replace("reranker: true", "reranker: false"))
    if projects_yaml is not None:
        (config / "projects.yaml").write_text(projects_yaml, encoding="utf-8")
    for name, state in [(n, "true") for n in turn_on] + [(n, "false") for n in turn_off]:
        name, _, part = name.partition(".")  # "editor.ai" = 그 파일의 ai 구획
        path = config / f"{name}.yaml"
        at = rf"(?m)^({part}:\n  enabled:) \w+" if part else r"(?m)^(enabled:) \w+"
        text, count = re.subn(at, rf"\1 {state}", path.read_text("utf-8"))
        assert count == 1, f"{name}: 스위치가 없습니다"
        path.write_text(text, encoding="utf-8")
    if core_only:
        import yaml

        for name in sorted(feature_names() - CORE_FEATURES):
            path = config / f"{name}.yaml"
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
            raw = raw if isinstance(raw, dict) else {}
            raw["enabled"] = False
            path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return Settings(
        _env_file=None,
        fake_llm=True,
        api_token=SecretStr(TOKEN),
        config_dir=config,
        runs_dir=tmp_path / "runs",
        db_path=tmp_path / "never.sqlite",
        data_dir=tmp_path / "data",
        static_dir=tmp_path / "no-dist",
    )


def make_app(tmp_path, **kw):
    from rra.composition import build_api

    app = build_api(make_settings(tmp_path, **kw), sse_poll_sec=0.01, today=lambda: TODAY)
    if kw.get("core_only"):
        # 틀 시험은 기능 문서 종류의 저장 규칙 없이 돈다. 꺼진 기능은 자기 `DOC_KINDS` 를
        # 공용 경로로 고치지 못하게 닫아 두는데(ADR 0092), 틀 시험은 그 종류(연구계획서·
        # 자가 점검 …)를 자리 표시로 쓴다. 닫는 동작은 test_api_extensions.py 가 본다.
        app.state.api_context.doc_guards.clear()
    return app


@pytest.fixture
async def app(tmp_path):
    return make_app(tmp_path, core_only=True)


def client_for(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


async def staff(c, number: str = "E2E-0001") -> dict:
    """사번 로그인 — 쿠키는 클라이언트에 남고, 바꾸는 요청에 넣을 CSRF 헤더를 돌려준다."""
    r = await c.post("/v1/session", json={"kind": "staff", "staff_no": number})
    assert r.status_code == 200, r.text
    return {"X-RRA-CSRF": r.json()["csrf"]}


async def guest(c) -> dict:
    r = await c.post(
        "/v1/session", json={"kind": "guest", "id": FAKE_GUEST[0], "password": FAKE_GUEST[1]}
    )
    assert r.status_code == 200, r.text
    return {"X-RRA-CSRF": r.json()["csrf"]}


async def new_run(c, headers) -> str:
    r = await c.post("/v1/runs", json=IDEA, headers=headers)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    for _ in range(3000):
        status = (await c.get(f"/v1/runs/{rid}", headers=headers)).json()["status"]
        if status in ("drafted", "failed", "invalid"):
            break
        await asyncio.sleep(0.01)
    return rid


# ── 경로 목록·분류 ──────────────────────────────────────────
def test_paths_match_the_contract_and_posts_are_plain(app):
    found = {
        (m, route.path)
        for route in app.routes
        for m in (getattr(route, "methods", None) or set())
        if getattr(route, "include_in_schema", False)
        and (
            route.path.startswith(("/v1/projects", "/v1/docs", "/v1/forms"))
            or route.path.endswith("/project")
        )
    }
    assert found == CONTRACT
    for method, path in CONTRACT:
        if method == "POST":
            real = path.replace("{project_id}", "p-aaaaaaaaaaaa")
            assert guest_cap.is_plain_post(real) and not guest_cap.is_ai_call("POST", real)


async def test_healthz_lists_feature_switches_without_login(client):
    body = (await client.get("/healthz")).json()
    assert body["features"]["projects"] is True
    # 과제에 기대지 않는 기능(알림·관리자 화면, ADR 0093)도 이름과 참/거짓만 나간다
    assert all(isinstance(on, bool) for on in body["features"].values())
    assert (await client.get("/v1/projects")).status_code == 401  # 과제는 로그인이 필요하다


# ── 과제 ────────────────────────────────────────────────────
async def test_project_create_get_patch_delete(client):
    assert (await client.get("/v1/projects", headers=AUTH)).json()["projects"] == []
    r = await client.post("/v1/projects", headers=AUTH, json={"title": " 배수 개선\x07 과제 "})
    assert r.status_code == 201
    project = r.json()["project"]
    pid = project["id"]
    assert project["title"] == "배수 개선 과제"  # 제어 문자 제거·공백 정리
    assert project["stage"] == "proposal" and project["stage_label"] == "제안"
    assert project["documents"] == [] and project["deadlines"] == []
    assert project["next_deadline"] is None and project["origin"] == "user"
    assert [s["label"] for s in r.json()["stages"]] == ["제안", "검토", "계획", "수행", "완료"]

    r = await client.patch(
        f"/v1/projects/{pid}",
        headers=AUTH,
        json={"started_on": "2026-12-01", "due_on": "2027-03-01"},
    )
    project = r.json()["project"]
    assert (
        r.status_code == 200
        and project["stage"] == "running"
        and project["title"] == "배수 개선 과제"
    )
    assert project["deadlines"] == [
        {"key": "due_on", "label": "완료예정일", "date": "2027-03-01", "basis": "", "days_left": 72}
    ]
    assert project["next_deadline"]["key"] == "due_on"
    assert [s["state"] for s in project["stage_steps"]] == [
        "past",
        "past",
        "past",
        "current",
        "todo",
    ]

    r = await client.patch(f"/v1/projects/{pid}", headers=AUTH, json={"due_on": None})
    assert r.json()["project"]["due_on"] is None and r.json()["project"]["next_deadline"] is None
    assert r.json()["project"]["started_on"] == "2026-12-01"  # 보내지 않은 칸은 그대로

    r = await client.patch(
        f"/v1/projects/{pid}", headers=AUTH, json={"due_on": "2026-01-01", "title": "새 이름"}
    )
    assert r.status_code == 422 and "완료예정일이 착수일보다" in r.json()["detail"]
    for bad in ({"title": ""}, {"title": None}, {"nope": 1}, {"due_on": "내일"}):
        assert (
            await client.patch(f"/v1/projects/{pid}", headers=AUTH, json=bad)
        ).status_code == 422
    assert (await client.post("/v1/projects", headers=AUTH, json={"title": ""})).status_code == 422

    listed = (await client.get("/v1/projects", headers=AUTH)).json()["projects"]
    assert [p["id"] for p in listed] == [pid]
    assert (await client.delete(f"/v1/projects/{pid}", headers=AUTH)).status_code == 204
    r = await client.get(f"/v1/projects/{pid}", headers=AUTH)
    assert r.status_code == 404 and r.json()["detail"] == "과제를 찾을 수 없습니다."
    assert r.headers["content-type"].startswith("application/problem+json")


async def test_existing_proposals_become_projects_when_listed(client):
    rid = await new_run(client, AUTH)
    listed = (await client.get("/v1/projects", headers=AUTH)).json()["projects"]
    assert len(listed) == 1
    project = listed[0]
    assert project["origin"] == "auto" and project["doc_count"] == 1
    doc = project["documents"][0]
    assert (doc["doc_id"], doc["kind"], doc["kind_label"], doc["source"]) == (
        rid,
        "proposal",
        "제안서",
        "run",
    )
    run = (await client.get(f"/v1/runs/{rid}", headers=AUTH)).json()
    assert doc["status"] == run["status"] and doc["updated_at"] == run["updated_at"]
    assert project["title"] == doc["title"] == run["title"]  # 과제 제목 = 제안서 제목
    assert (await client.get("/v1/projects", headers=AUTH)).json()["projects"] == listed  # 멱등

    r = await client.get(f"/v1/runs/{rid}/project", headers=AUTH)
    assert r.json() == {"project": {"id": project["id"], "title": project["title"]}}
    missing = await client.get("/v1/runs/20200101000000-deadbeef/project", headers=AUTH)
    assert missing.status_code == 404 and missing.json()["detail"] == "제안서를 찾을 수 없습니다."

    r = await client.delete(f"/v1/projects/{project['id']}", headers=AUTH)
    assert r.status_code == 409 and "문서가 남아" in r.json()["detail"]  # 제안서는 지우지 않는다


# ── 작업 문서 ───────────────────────────────────────────────
async def _project(c, headers=AUTH, title="문서 시험 과제") -> str:
    return (await c.post("/v1/projects", headers=headers, json={"title": title})).json()["project"][
        "id"
    ]


async def test_doc_create_save_versions_and_delete(client):
    pid = await _project(client)
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=AUTH,
        json={
            "kind": "expected_outcomes",
            "title": "예상 성과",
            "content": {"items": ["가\x00나"]},
        },
    )
    assert r.status_code == 201
    doc = r.json()["doc"]
    did = doc["id"]
    assert doc["kind_label"] == "예상 성과(안)" and doc["version"] == 1 and doc["form_id"] is None
    assert doc["content"] == {"items": ["가나"]} and doc["status_label"] == "작성 중"
    assert doc["project"] == {"id": pid, "title": "문서 시험 과제"}

    folder = (await client.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
    assert [(d["doc_id"], d["source"], d["status_label"]) for d in folder["documents"]] == [
        (did, "doc", "작성 중")
    ]

    # 읽었을 때의 버전(base_version) 없이는 저장할 수 없다 — 충돌 검사 없이 덮어쓰는 길은 없다
    blind = await client.put(f"/v1/docs/{did}", headers=AUTH, json={"content": {"items": ["x"]}})
    assert blind.status_code == 422
    same = await client.put(
        f"/v1/docs/{did}", headers=AUTH, json={"content": {"items": ["가나"]}, "base_version": 1}
    )
    assert same.json()["saved"] is False and same.json()["doc"]["version"] == 1
    saved = await client.put(
        f"/v1/docs/{did}",
        headers=AUTH,
        json={
            "content": {"items": ["다"]},
            "status": "done",
            "title": "예상 성과 v2",
            "base_version": 1,
        },
    )
    assert saved.json()["saved"] is True and saved.json()["doc"]["version"] == 2
    late = await client.put(
        f"/v1/docs/{did}", headers=AUTH, json={"title": "늦음", "base_version": 1}
    )
    assert late.status_code == 409 and "먼저 저장" in late.json()["detail"]
    bad_status = {"status": "published", "base_version": 2}
    assert (await client.put(f"/v1/docs/{did}", headers=AUTH, json=bad_status)).status_code == 422

    versions = (await client.get(f"/v1/docs/{did}/versions", headers=AUTH)).json()
    assert versions["current"] == 2
    assert [(v["version"], v["status"]) for v in versions["versions"]] == [
        (1, "draft"),
        (2, "done"),
    ]
    old = (await client.get(f"/v1/docs/{did}?version=1", headers=AUTH)).json()["doc"]
    assert old["content"] == {"items": ["가나"]} and old["latest_version"] == 2
    assert (await client.get(f"/v1/docs/{did}?version=7", headers=AUTH)).status_code == 404

    plain = await client.get(f"/v1/docs/{did}/hwpx", headers=AUTH)
    assert plain.status_code == 409 and "서식이 없는 문서" in plain.json()["detail"]

    assert (await client.delete(f"/v1/docs/{did}", headers=AUTH)).status_code == 204
    r = await client.get(f"/v1/docs/{did}", headers=AUTH)
    assert r.status_code == 404 and r.json()["detail"] == "문서를 찾을 수 없습니다."
    assert (await client.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"][
        "documents"
    ] == []


async def test_doc_creation_is_validated(client):
    pid = await _project(client)
    url = f"/v1/projects/{pid}/docs"
    for body in (
        {"kind": "proposal"},  # 제안서는 작업 문서가 아니다
        {"kind": "nope"},
        {"kind": "report", "form_id": "no_such_form"},
        {"kind": "report", "extra": 1},
        {},
    ):
        assert (await client.post(url, headers=AUTH, json=body)).status_code == 422, body
    r = await client.post("/v1/projects/p-zzzzzzzzzzzz/docs", headers=AUTH, json={"kind": "report"})
    assert r.status_code == 404
    r = await client.post("/v1/projects/..%2Fx/docs", headers=AUTH, json={"kind": "report"})
    assert r.status_code == 404


async def test_form_doc_downloads_as_hwpx_that_reparses(client):
    forms = (await client.get("/v1/forms", headers=AUTH)).json()["forms"]
    assert {"bylaw_annex03", "standard_annex02"} <= {f["id"] for f in forms}
    plan = next(f for f in forms if f["id"] == "bylaw_annex03")
    assert plan["name"] and plan["sections"] and "anchor" not in plan["sections"][0]
    text_key = next(s["key"] for s in plan["sections"] if s["kind"] == "text")

    pid = await _project(client)
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=AUTH,
        json={"kind": "research_plan", "title": "연구계획서", "form_id": "bylaw_annex03"},
    )
    doc = r.json()["doc"]
    did = doc["id"]
    assert doc["form_id"] == "bylaw_annex03" and doc["form_name"] == plan["name"]
    assert set(doc["content"]["values"]) == {s["key"] for s in plan["sections"]}  # 빈 값으로 시작

    marker = "시험용 문구 가나다 <b>&"
    r = await client.put(
        f"/v1/docs/{did}",
        headers=AUTH,
        json={"content": {"values": {text_key: marker}}, "base_version": 1},
    )
    assert r.status_code == 200 and r.json()["doc"]["content"]["values"][text_key] == marker
    # 서식에 맞지 않는 값 — 안내에는 서식 이름·항목 제목만 (서식 id·항목 key 같은 내부 이름 없음)
    text_title = next(s["title"] for s in plan["sections"] if s["key"] == text_key)
    for values, word in (
        ({"no_such_item": "x"}, "서식에 없는 항목"),
        ({text_key: {"글이": "아니다"}}, text_title),
        (["목록"], "모양"),
    ):
        bad = await client.put(
            f"/v1/docs/{did}", headers=AUTH, json={"content": {"values": values}, "base_version": 2}
        )
        detail = bad.json()["detail"]
        assert bad.status_code == 422 and word in detail and plan["name"] in detail, detail
        assert "bylaw_annex03" not in detail and "no_such_item" not in detail
        assert text_key not in detail or text_key in plan["name"] + text_title

    r = await client.get(f"/v1/docs/{did}/hwpx", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "application/hwp+zip"
    disposition = r.headers["content-disposition"]
    assert 'filename="bylaw_annex03-20261219.hwpx"' in disposition  # ASCII 대체 이름
    assert "_20261219.hwpx" in disposition and "filename*=UTF-8''" in disposition
    assert r.headers["x-rra-version"] == "2"
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:  # 재파싱 검증 — XML 이 깨지지 않았다
        names = z.namelist()
        assert names[0] == "mimetype" and any(n.endswith("section0.xml") for n in names)
        body = "".join(
            "".join(ElementTree.fromstring(z.read(n)).itertext())
            for n in names
            if n.endswith(".xml") and "section" in n
        )
    assert marker in body  # 값이 글자 그대로(태그가 아니라) 들어갔다


# ── 소유자 격리·계정 종류 ───────────────────────────────────
async def test_owner_isolation_between_staff_guest_and_admin(app):
    async with (
        client_for(app) as a,
        client_for(app) as b,
        client_for(app) as g,
        client_for(app) as adm,
    ):
        ha, hb, hg = await staff(a, "E2E-0001"), await staff(b, "E2E-0002"), await guest(g)
        pid = await _project(a, ha, "가 직원의 과제")
        r = await a.post(
            f"/v1/projects/{pid}/docs", headers=ha, json={"kind": "report", "title": "보고"}
        )
        did = r.json()["doc"]["id"]

        for other, headers in ((b, hb), (g, hg)):
            assert (await other.get("/v1/projects")).json()["projects"] == []
            for method, url, body in (
                ("GET", f"/v1/projects/{pid}", None),
                ("PATCH", f"/v1/projects/{pid}", {"title": "남이 고침"}),
                ("DELETE", f"/v1/projects/{pid}", None),
                ("POST", f"/v1/projects/{pid}/docs", {"kind": "report"}),
                ("GET", f"/v1/docs/{did}", None),
                ("PUT", f"/v1/docs/{did}", {"title": "남이 고침", "base_version": 1}),
                ("DELETE", f"/v1/docs/{did}", None),
                ("GET", f"/v1/docs/{did}/versions", None),
                ("GET", f"/v1/docs/{did}/hwpx", None),
            ):
                r = await other.request(method, url, json=body, headers=headers)
                assert r.status_code == 404, (method, url)

        # 공용 계정도 자기 과제는 만들고 본다
        gp = await _project(g, hg, "공용 계정의 과제")
        assert [p["id"] for p in (await g.get("/v1/projects")).json()["projects"]] == [gp]

        # 관리자(토큰)는 전부 보고 열 수 있다 — 제안서와 같은 규칙
        everything = (await adm.get("/v1/projects", headers=AUTH)).json()["projects"]
        assert {p["id"] for p in everything} == {pid, gp}
        assert (await adm.get(f"/v1/projects/{pid}", headers=AUTH)).status_code == 200
        assert (await adm.get(f"/v1/docs/{did}", headers=AUTH)).json()["doc"]["title"] == "보고"
        # 주인의 것은 그대로
        assert (await a.get(f"/v1/projects/{pid}")).json()["project"]["title"] == "가 직원의 과제"


async def test_changing_requests_need_csrf_with_a_session_cookie(client):
    headers = await staff(client)
    assert (await client.post("/v1/projects", json={"title": "x"})).status_code == 403
    r = await client.post("/v1/projects", json={"title": "x"}, headers=headers)
    assert r.status_code == 201
    pid = r.json()["project"]["id"]
    assert (await client.patch(f"/v1/projects/{pid}", json={"title": "y"})).status_code == 403
    assert (await client.delete(f"/v1/projects/{pid}")).status_code == 403
    assert (await client.get(f"/v1/projects/{pid}")).status_code == 200  # 읽기는 쿠키만


async def test_doc_access_hook_shares_only_the_current_body_and_hwpx(app):
    """C1 공유가 꽂을 자리 — `ctx.add_doc_access` 가 허락한 문서는 다른 사람도 **지금 버전의 본문과
    한글 파일만** 본다. 옛 버전·버전 목록·첨부 이름·소유자의 과제는 주지 않고, 고칠 수 없다."""
    ctx = app.state.api_context
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        pid = await _project(a, ha, "소유자의 과제 제목")
        created = await a.post(
            f"/v1/projects/{pid}/docs",
            headers=ha,
            json={"kind": "research_plan", "title": "공유", "form_id": "bylaw_annex03"},
        )
        did = created.json()["doc"]["id"]
        owner_key = ctx.projects.find_doc_owner(did)
        ctx.projects.save_file(owner_key, did, "소유자만 보는 원문.hwpx", b"abc")
        saved = await a.put(
            f"/v1/docs/{did}", headers=ha, json={"title": "공유 v2", "base_version": 1}
        )
        assert saved.json()["doc"]["version"] == 2
        assert (await b.get(f"/v1/docs/{did}")).status_code == 404

        ctx.add_doc_access("shares", lambda doc, who: doc.id == did and who.kind == "staff")
        seen = (await b.get(f"/v1/docs/{did}")).json()["doc"]
        assert seen["title"] == "공유 v2" and seen["version"] == 2 and seen["shared"] is True
        assert not {"project", "files", "meta", "status", "latest_version"} & set(seen)  # ADR 0125
        assert pid not in str(seen) and "소유자의 과제 제목" not in str(seen)
        assert (await b.get(f"/v1/docs/{did}/hwpx")).status_code == 200  # 지금 버전의 한글 파일

        for url in (f"/v1/docs/{did}?version=1", f"/v1/docs/{did}?version=2"):
            assert (await b.get(url)).status_code == 404, url  # 버전을 짚어 여는 것은 소유자만
        assert (await b.get(f"/v1/docs/{did}/versions")).status_code == 404
        assert (await b.get(f"/v1/docs/{did}/hwpx?version=1")).status_code == 404
        r = await b.put(
            f"/v1/docs/{did}", json={"title": "받은 사람이 고침", "base_version": 2}, headers=hb
        )
        assert r.status_code == 404
        assert (await b.delete(f"/v1/docs/{did}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/projects/{pid}")).status_code == 404  # 과제는 열리지 않는다

        # 소유자에게는 종전 그대로 (과제·첨부 이름·옛 버전)
        mine = (await a.get(f"/v1/docs/{did}")).json()["doc"]
        assert mine["shared"] is False and mine["project"]["id"] == pid
        assert mine["files"] == ["소유자만 보는 원문.hwpx"]
        assert (await a.get(f"/v1/docs/{did}?version=1")).json()["doc"]["title"] == "공유"

        # 공용 계정은 판정이 허락하지 않았다 — 열리지 않는다
        async with client_for(app) as g:
            await guest(g)
            assert (await g.get(f"/v1/docs/{did}")).status_code == 404


async def test_hooks_extend_the_project_response(app):
    """B3 기한·B4 예상 성과가 꽂을 자리 — 과제 응답의 기한에 합쳐지고, 기능 이름의 칸이 더해진다."""
    from rra.domain.models.project import Deadline

    ctx = app.state.api_context
    async with client_for(app) as c:
        created = await c.post(
            "/v1/projects", headers=AUTH, json={"title": "기한", "due_on": "2027-03-01"}
        )
        pid = created.json()["project"]["id"]
        kickoff = Deadline(
            key="kickoff", label="착수 보고", date=date(2027, 1, 20), basis="세칙 제27조"
        )
        ctx.add_deadline_source("deadlines", lambda p, today: [kickoff] if p.due_on else [])
        ctx.add_project_field("outcomes", lambda p, who: {"count": 2, "by": who.kind})
        project = (await c.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
        assert [d["key"] for d in project["deadlines"]] == ["kickoff", "due_on"]
        assert project["next_deadline"] == {
            "key": "kickoff",
            "label": "착수 보고",
            "date": "2027-01-20",
            "basis": "세칙 제27조",
            "days_left": 32,
        }
        assert project["outcomes"] == {"count": 2, "by": "admin"}
        listed = (await c.get("/v1/projects", headers=AUTH)).json()["projects"]
        assert listed[0]["outcomes"]["count"] == 2


def test_hook_name_clashes_stop_at_registration_not_at_request_time(app):
    """칸·이름 겹침은 등록할 때(앱이 뜰 때) 오류다 — 요청 중에 500 으로 드러나지 않는다."""
    from rra.entrypoints.views_projects import PROJECT_FIELDS, project_payload

    ctx = app.state.api_context
    ctx.add_project_field("outcomes", lambda p, who: 1)
    ctx.add_deadline_source("deadlines", lambda p, today: [])
    ctx.add_doc_access("shares", lambda doc, who: False)
    with pytest.raises(ValueError, match="겹칩니다"):
        ctx.add_project_field("outcomes", lambda p, who: 2)
    with pytest.raises(ValueError, match="겹칩니다"):
        ctx.add_deadline_source("deadlines", lambda p, today: [])
    with pytest.raises(ValueError, match="겹칩니다"):
        ctx.add_doc_access("shares", lambda doc, who: True)
    for base in ("title", "documents", "deadlines", "next_deadline", "stage"):
        with pytest.raises(ValueError, match="이미 있는 칸"):
            ctx.add_project_field(base, lambda p, who: "덮어쓰기")
    for bad in ("Bad Name", "", "1abc", "a-b", None):
        with pytest.raises(ValueError, match="이름은"):
            ctx.add_project_field(bad, lambda p, who: 1)
    # 기본 칸 목록이 실제 응답의 칸과 같다 (목록이 어긋나면 여기서 멈춘다)
    from rra.domain.models.project import Project

    plain = project_payload(Project(id="p-aaaaaaaaaaaa", user="u"), today=TODAY, clean=str)
    assert set(plain) == set(PROJECT_FIELDS) == set(ctx.reserved_fields)


async def test_a_failing_hook_is_skipped_and_logged_not_a_500(app, caplog):
    """확장 훅 하나가 요청 중에 예외를 내도 과제 목록·폴더·만들기·고치기는 그대로 된다 — 그 훅만
    빠지고 기능 이름이 로그에 남는다. 저장이 끝난 POST·PATCH 가 500 이 되어 다시 눌러 중복이 생기는
    일이 없다."""
    import logging

    from rra.domain.models.project import Deadline

    ctx = app.state.api_context
    good = Deadline(key="kickoff", label="착수 보고", date=date(2027, 1, 20))

    def boom(*_args):
        raise RuntimeError("비밀이 든 오류 문구")

    ctx.add_project_field("broken_field", boom)
    ctx.add_project_field("outcomes", lambda p, who: {"count": 1})
    ctx.add_deadline_source("broken_deadlines", boom)
    ctx.add_deadline_source("not_deadlines", lambda p, today: ["기한이 아닌 값"])
    ctx.add_deadline_source(
        "clashing", lambda p, today: [good, good.model_copy(update={"key": "due_on"})]
    )
    ctx.add_doc_access("broken_access", boom)
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a, "E2E-0001")
        await staff(b, "E2E-0002")
        with caplog.at_level(logging.WARNING, logger="rra.api.projects"):
            made = await a.post(
                "/v1/projects", headers=ha, json={"title": "훅", "due_on": "2027-03-01"}
            )
            assert made.status_code == 201  # 만들기가 500 이 아니다
            pid = made.json()["project"]["id"]
            assert len((await a.get("/v1/projects")).json()["projects"]) == 1  # 중복 없음
            patched = await a.patch(f"/v1/projects/{pid}", headers=ha, json={"title": "훅 2"})
            assert patched.status_code == 200
            project = (await a.get(f"/v1/projects/{pid}")).json()["project"]
            assert project["title"] == "훅 2" and project["outcomes"] == {"count": 1}
            assert "broken_field" not in project  # 깨진 훅의 칸만 빠진다
            # 겹친 key(due_on)는 버리고 먼저 온 것(과제의 완료예정일)이 남는다
            assert [d["key"] for d in project["deadlines"]] == ["kickoff", "due_on"]
            assert project["deadlines"][1]["label"] == "완료예정일"
            did = (
                await a.post(f"/v1/projects/{pid}/docs", headers=ha, json={"kind": "report"})
            ).json()["doc"]["id"]
            assert (await b.get(f"/v1/docs/{did}")).status_code == 404  # 판정이 깨지면 열지 않는다
    lines = [r.getMessage() for r in caplog.records]
    for expected in (
        "api.projects.hook_failed kind=field feature=broken_field error=RuntimeError",
        "api.projects.hook_failed kind=deadline feature=broken_deadlines error=RuntimeError",
        "api.projects.hook_failed kind=deadline feature=not_deadlines error=TypeError",
        "api.projects.deadline_dropped feature=clashing count=1",
        "api.projects.hook_failed kind=doc_access feature=broken_access error=RuntimeError",
    ):
        assert expected in lines, expected
    assert "비밀이 든 오류 문구" not in "".join(lines)  # 오류 문구는 남기지 않는다


async def test_unreadable_project_or_doc_is_a_plain_notice_not_a_500(app, caplog):
    """깨진 과제·문서 파일을 직접 열면 500 이 아니라 안내 — 파일 이름 없이, 로그는 종류와 id."""
    import logging

    from rra.application.ports import DocUnreadable, ProjectUnreadable

    store = app.state.api_context.projects.store
    async with client_for(app) as c:
        pid = await _project(c)
        other = await _project(c, title="읽히는 과제")
        did = (
            await c.post(f"/v1/projects/{pid}/docs", headers=AUTH, json={"kind": "report"})
        ).json()["doc"]["id"]
        real_project, real_doc = store.load_project, store.load_doc

        def broken_project(user, project_id):
            if project_id == pid:
                raise ProjectUnreadable("과제 파일을 읽을 수 없습니다.")
            return real_project(user, project_id)

        def broken_doc(user, doc_id):
            if doc_id == did:
                raise DocUnreadable("문서 파일을 읽을 수 없습니다.")
            return real_doc(user, doc_id)

        store.load_project, store.load_doc = broken_project, broken_doc
        with caplog.at_level(logging.WARNING, logger="rra.api.projects"):
            for method, url, body in (
                ("GET", f"/v1/projects/{pid}", None),
                ("PATCH", f"/v1/projects/{pid}", {"title": "고치기"}),
                ("DELETE", f"/v1/projects/{pid}", None),
                ("POST", f"/v1/projects/{pid}/docs", {"kind": "report"}),
            ):
                r = await c.request(method, url, headers=AUTH, json=body)
                assert r.status_code == 409 and r.json()["code"] == "project_unreadable", url
                assert r.json()["detail"] == "이 과제를 읽을 수 없습니다. 관리자에게 알려 주십시오."
                assert ".json" not in r.text and "_projects" not in r.text
            for method, url, body in (
                ("GET", f"/v1/docs/{did}", None),
                ("PUT", f"/v1/docs/{did}", {"title": "고치기", "base_version": 1}),
                ("GET", f"/v1/docs/{did}/versions", None),
                ("GET", f"/v1/docs/{did}/hwpx", None),
                ("DELETE", f"/v1/docs/{did}", None),
            ):
                r = await c.request(method, url, headers=AUTH, json=body)
                assert r.status_code == 409 and r.json()["code"] == "doc_unreadable", url
                assert r.headers["content-type"].startswith("application/problem+json")
            # 읽히는 과제는 그대로 열린다
            assert (await c.get(f"/v1/projects/{other}", headers=AUTH)).status_code == 200
    lines = [r.getMessage() for r in caplog.records]
    assert f"api.projects.unreadable kind=project id={pid}" in lines
    assert f"api.projects.unreadable kind=doc id={did}" in lines


async def test_project_dates_are_validated_by_the_domain_rule(client):
    """착수일·완료예정일 — 2000-01-01 ~ 2100-12-31 밖이면 422, 완료예정일이 착수일보다 앞서면 422.
    만들기·고치기 둘 다. 안내는 화면용 문구(내부 코드 없음)."""
    for body in (
        {"title": "x", "started_on": "0002-12-31"},  # 입력 도중의 값이 그대로 온 경우
        {"title": "x", "due_on": "1999-12-31"},
        {"title": "x", "due_on": "2101-01-01"},
        {"title": "x", "started_on": "2027-02-01", "due_on": "2027-01-31"},
    ):
        r = await client.post("/v1/projects", headers=AUTH, json=body)
        assert r.status_code == 422, body
        detail = r.json()["detail"]
        assert "착수일" in detail or "완료예정일" in detail
        assert "started_on" not in detail and "due_on" not in detail
    assert (await client.get("/v1/projects", headers=AUTH)).json()["projects"] == []

    ok = {"title": "경계", "started_on": "2000-01-01", "due_on": "2100-12-31"}
    pid = (await client.post("/v1/projects", headers=AUTH, json=ok)).json()["project"]["id"]
    for patch, word in (
        ({"started_on": "0002-12-31"}, "착수일은 2000년부터 2100년 사이"),
        ({"due_on": "0202-01-01"}, "완료예정일은 2000년부터 2100년 사이"),
        ({"due_on": "1999-01-01"}, "완료예정일은 2000년부터"),
        ({"started_on": "2100-12-31", "due_on": "2100-12-30"}, "완료예정일이 착수일보다 빠릅니다."),
    ):
        r = await client.patch(f"/v1/projects/{pid}", headers=AUTH, json=patch)
        assert r.status_code == 422 and word in r.json()["detail"], patch
    kept = (await client.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
    assert (kept["started_on"], kept["due_on"]) == (
        "2000-01-01",
        "2100-12-31",
    )  # 거절된 값은 저장 안 됨


async def test_document_kind_must_match_the_form(client):
    """서식이 만드는 문서 종류가 정해져 있으면 그 종류로만 만든다 — 다른 종류·제안서 서식은 422."""
    forms = (await client.get("/v1/forms", headers=AUTH)).json()["forms"]
    bound = next(f for f in forms if f["doc_kind"] and f["renderer"] != "proposal")
    proposal = next(f for f in forms if f["renderer"] == "proposal")
    pid = await _project(client)
    url = f"/v1/projects/{pid}/docs"
    other = "report" if bound["doc_kind"] != "report" else "promo"
    r = await client.post(url, headers=AUTH, json={"kind": other, "form_id": bound["id"]})
    assert r.status_code == 422 and "문서만 만들 수 있습니다" in r.json()["detail"]
    assert bound["id"] not in r.json()["detail"] and bound["doc_kind"] not in r.json()["detail"]
    r = await client.post(url, headers=AUTH, json={"kind": "report", "form_id": proposal["id"]})
    assert r.status_code == 422 and "새 제안서" in r.json()["detail"]
    r = await client.post(
        url, headers=AUTH, json={"kind": bound["doc_kind"], "form_id": bound["id"]}
    )
    assert r.status_code == 201
    free = next((f for f in forms if not f["doc_kind"] and f["renderer"] != "proposal"), None)
    if free is not None:  # 서식의 문서 종류가 비어 있으면 어느 종류든 된다
        r = await client.post(url, headers=AUTH, json={"kind": "report", "form_id": free["id"]})
        assert r.status_code == 201
    assert len(
        (await client.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]["documents"]
    ) == (2 if free is not None else 1)


async def test_deeply_nested_content_is_refused_before_it_is_stored(client):
    """300겹 배열 — 저장되기 전에 422. (저장되면 그 문서를 읽을 때마다 500 이었다.)"""
    deep: list = []
    for _ in range(300):
        deep = [deep]
    pid = await _project(client)
    url = f"/v1/projects/{pid}/docs"
    r = await client.post(url, headers=AUTH, json={"kind": "report", "content": {"rows": deep}})
    assert r.status_code == 422 and "너무 깊습니다" in r.json()["detail"]
    did = (await client.post(url, headers=AUTH, json={"kind": "report"})).json()["doc"]["id"]
    r = await client.put(
        f"/v1/docs/{did}", headers=AUTH, json={"content": {"rows": deep}, "base_version": 1}
    )
    assert r.status_code == 422
    doc = (await client.get(f"/v1/docs/{did}", headers=AUTH)).json()["doc"]
    assert doc["version"] == 1 and doc["content"] == {}  # 저장되지 않았고 문서는 계속 열린다


# ── 본문 상한 ───────────────────────────────────────────────
async def test_doc_save_allows_up_to_the_configured_size(tmp_path):
    app = make_app(
        tmp_path, core_only=True, projects_yaml="max_doc_bytes: 200000\nmax_file_bytes: 400000\n"
    )
    async with client_for(app) as c:
        pid = await _project(c)
        did = (
            await c.post(f"/v1/projects/{pid}/docs", headers=AUTH, json={"kind": "report"})
        ).json()["doc"]["id"]
        big = {"content": {"text": "가" * 50_000}}  # 약 150 KB — 기본 상한(64 KB)보다 크다
        r = await c.put(f"/v1/docs/{did}", headers=AUTH, json={**big, "base_version": 1})
        assert r.status_code == 200 and r.json()["saved"] is True
        r = await c.post(f"/v1/projects/{pid}/docs", headers=AUTH, json={"kind": "report", **big})
        assert r.status_code == 201
        huge = {"content": {"text": "가" * 80_000}}  # 약 240 KB — 설정한 상한을 넘는다
        r = await c.put(f"/v1/docs/{did}", headers=AUTH, json={**huge, "base_version": 2})
        assert r.status_code == 413 and r.json()["code"] == "doc_too_large"
        # 다른 경로의 상한은 그대로다
        r = await c.patch(f"/v1/projects/{pid}", headers=AUTH, json={"title": "가" * 50_000})
        assert r.status_code == 413 and "code" not in r.json()

        # 실제로 조립된 규칙: 기능 접두어 아래에서도 `…/files` 로 끝나는 올리기만 파일 상한까지
        # 풀리고, 다른 POST·PUT 은 기본 상한(64 KB) 그대로다
        raw = {**AUTH, "content-type": "application/octet-stream"}
        mid, over = b"x" * 300_000, b"x" * 500_000  # 기본 상한 < mid < 파일 상한(400 KB) < over
        for method, url in (
            ("POST", "/v1/trends/ai/report"),
            ("POST", "/v1/refine/upload"),
            ("PUT", f"/v1/projects/{pid}"),
            ("POST", f"/v1/docs/{did}"),  # 문서 저장은 PUT 만 풀린다
            ("PUT", f"/v1/docs/{did}/extra"),
            ("POST", "/v1/runs/files"),  # 기능 접두어 밖
            ("POST", "/v1/refine/files/a/b"),  # `files` 뒤에는 이름 한 조각까지만
            ("GET", "/v1/refine/files"),
        ):
            r = await c.request(method, url, headers=raw, content=mid)
            assert r.status_code == 413 and "code" not in r.json(), (method, url)
        for method, url in (
            ("POST", "/v1/refine/files"),
            ("PUT", f"/v1/docs/{did}/files/원문.hwpx"),
            ("POST", "/v1/patents/prior-art/files"),
        ):
            r = await c.request(method, url, headers=raw, content=mid)
            assert r.status_code != 413, (method, url)  # 상한을 지났다 (경로가 없어 404·405)
            r = await c.request(method, url, headers=raw, content=over)
            assert r.status_code == 413 and r.json()["code"] == "file_too_large", (method, url)


# ── 스위치 off ──────────────────────────────────────────────
def _standalone_features() -> set[str]:
    """과제 폴더가 꺼져도 사는 기능 — 조립·경로 확장 모듈 가운데 `NEEDS_PROJECTS = False` 인 것.
    기능이 늘어도 이 시험을 고치지 않게 실제 모듈에서 읽는다."""
    import importlib
    import pkgutil

    names: set[str] = set()
    for package in ("rra.compose_ext", "rra.entrypoints.api.ext"):
        pkg = importlib.import_module(package)
        for info in pkgutil.iter_modules(pkg.__path__):
            if info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{package}.{info.name}")
            if getattr(module, "NEEDS_PROJECTS", True) is False:
                names.add(info.name)
    return names


async def test_switch_off_hides_every_path_and_reports_false(tmp_path):
    app = make_app(tmp_path, core_only=True, projects_yaml="enabled: false\n")
    async with client_for(app) as c:
        features = (await c.get("/healthz")).json()["features"]
        assert features["projects"] is False
        # 과제에 기대는 기능은 함께 꺼지고, `NEEDS_PROJECTS = False` 를 적은 기능만 남는다
        assert {name for name, on in features.items() if on} <= _standalone_features()
        assert {"admin", "notifications"} <= _standalone_features()
        for method, url in (
            ("GET", "/v1/projects"),
            ("POST", "/v1/projects"),
            ("GET", "/v1/projects/p-aaaaaaaaaaaa"),
            ("PATCH", "/v1/projects/p-aaaaaaaaaaaa"),
            ("DELETE", "/v1/projects/p-aaaaaaaaaaaa"),
            ("POST", "/v1/projects/p-aaaaaaaaaaaa/docs"),
            ("GET", "/v1/docs/d-aaaaaaaaaaaa"),
            ("PUT", "/v1/docs/d-aaaaaaaaaaaa"),
            ("GET", "/v1/docs/d-aaaaaaaaaaaa/hwpx"),
            ("GET", "/v1/forms"),
        ):
            r = await c.request(method, url, headers=AUTH, json={"title": "x"})
            assert r.status_code == 404, (method, url)
            assert r.headers["content-type"].startswith("application/problem+json")
        # 제안서는 종전 그대로 만들고 본다 — 과제 파일은 생기지 않는다
        rid = await new_run(c, AUTH)
        assert [r["run_id"] for r in (await c.get("/v1/runs", headers=AUTH)).json()["runs"]] == [
            rid
        ]
    assert app.state.api_context.projects is None


# ── 문서 저장 규칙 훅 (ctx.add_doc_guard) ─────────────────────
async def test_doc_guard_runs_on_the_shared_create_and_save_paths(app, caplog):
    """기능이 건 저장 규칙은 공용 경로(만들기·저장)에서도 돈다 — 규칙이 고친 내용이 저장되고,
    받지 않으면 422 이고 저장되지 않는다. 다른 종류의 문서에는 끼어들지 않는다."""
    import logging

    from rra.domain.rules.project_docs import GuardRejected

    ctx = app.state.api_context
    seen: list[tuple[str | None, dict]] = []

    def guard(doc, content, who):
        seen.append((doc.id if doc is not None else None, dict(content)))
        if content.get("bad"):
            raise GuardRejected("출처가 없는 문장은 저장할 수 없습니다.")
        return {**content, "checked": True}

    ctx.add_doc_guard("sample_guard", "trend_report", guard)
    async with client_for(app) as c:
        h = await staff(c, "E2E-0001")
        pid = (await c.post("/v1/projects", headers=h, json={"title": "규칙"})).json()["project"][
            "id"
        ]
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            headers=h,
            json={"kind": "trend_report", "content": {"text": "가"}},
        )
        assert made.status_code == 201
        doc = made.json()["doc"]
        assert doc["content"] == {"text": "가", "checked": True}
        assert seen[-1][0] is None  # 만들 때는 지금 문서가 없다

        bad = await c.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"content": {"bad": True}, "base_version": doc["version"]},
        )
        assert bad.status_code == 422 and "출처가 없는 문장" in bad.json()["detail"]
        again = (await c.get(f"/v1/docs/{doc['id']}")).json()["doc"]
        assert again["version"] == doc["version"] and again["content"]["text"] == "가"

        ok = await c.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"content": {"text": "나"}, "base_version": doc["version"]},
        )
        assert ok.status_code == 200 and ok.json()["doc"]["content"] == {
            "text": "나",
            "checked": True,
        }
        assert seen[-1][0] == doc["id"]  # 고칠 때는 지금 문서를 받는다

        # 제목만 바꾸는 저장은 내용 규칙을 부르지 않는다
        calls = len(seen)
        title_only = await c.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"title": "새 제목", "base_version": ok.json()["doc"]["version"]},
        )
        assert title_only.status_code == 200 and len(seen) == calls

        # 다른 종류는 규칙 밖
        other = await c.post(
            f"/v1/projects/{pid}/docs", headers=h, json={"kind": "report", "content": {"bad": True}}
        )
        assert other.status_code == 201 and len(seen) == calls

        # 규칙이 깨지면(ValueError 가 아닌 예외) 받지 않는다 — 검사 없이 저장되지 않는다
        def broken(doc, content, who):
            raise RuntimeError("비밀이 든 오류 문구")

        ctx.add_doc_guard("broken_guard", "slides", broken)
        with caplog.at_level(logging.WARNING, logger="rra.api.projects"):
            r = await c.post(
                f"/v1/projects/{pid}/docs", headers=h, json={"kind": "slides", "content": {}}
            )
        assert r.status_code == 422 and "비밀" not in r.text
        assert (
            "api.projects.hook_failed kind=doc_guard feature=broken_guard error=RuntimeError"
            in [rec.getMessage() for rec in caplog.records]
        )
        kinds = [
            d["kind"] for d in (await c.get(f"/v1/projects/{pid}")).json()["project"]["documents"]
        ]
        assert "slides" not in kinds


def test_doc_guard_registration_rules(app):
    ctx = app.state.api_context
    ctx.add_doc_guard("sample_guard", "trend_report", lambda d, c, w: c)
    ctx.add_doc_guard("sample_guard", "self_check", lambda d, c, w: c)  # 한 기능이 여러 종류에
    with pytest.raises(ValueError):
        ctx.add_doc_guard("other_guard", "trend_report", lambda d, c, w: c)  # 종류마다 하나
    with pytest.raises(ValueError):
        ctx.add_doc_guard("Bad Name", "promo", lambda d, c, w: c)
    for bad_kind in ("../x", "trend_reports", "proposal", ""):  # 모르는 종류·오타·제안서
        with pytest.raises(ValueError):
            ctx.add_doc_guard("sample_guard", bad_kind, lambda d, c, w: c)

    async def coro(d, c, w):
        return c

    with pytest.raises(ValueError):
        ctx.add_doc_guard("sample_guard", "slides", coro)  # async 는 거절(부르면 늘 422 가 된다)


async def test_doc_guard_closes_on_bad_output_and_hides_internal_messages(app, caplog):
    """규칙이 None·검증 오류·다른 ValueError 를 내면 받지 않고, 내부 문구는 화면에 나가지 않는다.
    GuardRejected 문구는 제어 문자를 지우고 300자로 자른다. 내용 없이 만들어도 규칙을 거치고,
    규칙이 돌려준 값도 저장 전에 같은 정리를 거친다."""
    import logging

    from pydantic import BaseModel

    from rra.domain.rules.project_docs import GuardRejected

    class Body(BaseModel):
        sources: list[int]

    ctx = app.state.api_context
    mode = {"v": "ok"}
    calls: list[dict] = []

    def guard(doc, content, who):
        calls.append(dict(content))
        if mode["v"] == "none":
            return None
        if mode["v"] == "pydantic":
            Body.model_validate(content)
        if mode["v"] == "value":
            raise ValueError("내부 문구 XYZ")
        if mode["v"] == "long":
            raise GuardRejected("가\x07" + "나" * 400)
        return {**content, "note": "a\x07b"}

    ctx.add_doc_guard("sample_guard", "trend_report", guard)
    async with client_for(app) as c:
        h = await staff(c, "E2E-0001")
        pid = (await c.post("/v1/projects", headers=h, json={"title": "닫기"})).json()["project"][
            "id"
        ]
        # 내용 없이 만들어도(기본 내용) 규칙을 거친다 — 우회 길 없음
        made = await c.post(f"/v1/projects/{pid}/docs", headers=h, json={"kind": "trend_report"})
        assert made.status_code == 201 and calls == [{}]
        doc = made.json()["doc"]
        assert doc["content"] == {"note": "ab"}  # 규칙이 넣은 제어 문자도 지워져 저장된다

        def stored(doc_id):  # 응답이 아니라 저장소에 남은 값
            return ctx.projects.get_doc(ctx.projects.find_doc_owner(doc_id), doc_id).content

        assert stored(doc["id"]) == {"note": "ab"}
        saved = await c.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"content": {"text": "다"}, "base_version": doc["version"]},
        )
        assert saved.status_code == 200
        assert stored(doc["id"]) == {"text": "다", "note": "ab"}  # 저장 경로도 규칙 출력을 정리
        doc = saved.json()["doc"]
        with caplog.at_level(logging.WARNING, logger="rra.api.projects"):
            for v in ("none", "pydantic", "value"):
                mode["v"] = v
                r = await c.put(
                    f"/v1/docs/{doc['id']}",
                    headers=h,
                    json={"content": {"text": "비밀입력값XYZ"}, "base_version": doc["version"]},
                )
                assert r.status_code == 422, v
                assert r.json()["detail"] == "이 문서는 이 경로로 저장할 수 없습니다.", v
                assert "XYZ" not in r.text and "pydantic" not in r.text
        assert (
            sum("kind=doc_guard feature=sample_guard" in rec.getMessage() for rec in caplog.records)
            == 3
        )
        mode["v"] = "long"
        r = await c.put(
            f"/v1/docs/{doc['id']}",
            headers=h,
            json={"content": {"text": "가"}, "base_version": doc["version"]},
        )
        detail = r.json()["detail"]
        assert r.status_code == 422 and "\x07" not in detail and len(detail) <= 300
        assert (await c.get(f"/v1/docs/{doc['id']}")).json()["doc"]["version"] == doc["version"]
