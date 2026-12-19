"""과제 폴더 REST (ADR 0092) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.

경로 목록·POST 분류, 과제 만들기·고치기·지우기, 제안서의 자동 편입, 작업 문서 저장·버전·한글 파일,
소유자 격리(사번·공용 계정·관리자), CSRF, 본문 상한, 스위치 off, `/healthz features`.
자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import asyncio
import io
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


def make_settings(tmp_path, *, projects_yaml: str | None = None) -> Settings:
    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("proposal_korail.hwpx"))
    pipeline = config / "pipeline.yaml"  # 재순위 모델 폴더가 있는 기계에서도 모델 없이 돈다
    pipeline.write_text(pipeline.read_text().replace("reranker: true", "reranker: false"))
    if projects_yaml is not None:
        (config / "projects.yaml").write_text(projects_yaml, encoding="utf-8")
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

    return build_api(make_settings(tmp_path, **kw), sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return make_app(tmp_path)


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
    assert body["features"] == {"projects": True}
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
        "done",
        "done",
        "done",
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
    assert doc["kind_label"] == "예상 성과" and doc["version"] == 1 and doc["form_id"] is None
    assert doc["content"] == {"items": ["가나"]} and doc["status_label"] == "작성 중"
    assert doc["project"] == {"id": pid, "title": "문서 시험 과제"}

    folder = (await client.get(f"/v1/projects/{pid}", headers=AUTH)).json()["project"]
    assert [(d["doc_id"], d["source"], d["status_label"]) for d in folder["documents"]] == [
        (did, "doc", "작성 중")
    ]

    same = await client.put(f"/v1/docs/{did}", headers=AUTH, json={"content": {"items": ["가나"]}})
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
    assert (
        await client.put(f"/v1/docs/{did}", headers=AUTH, json={"status": "published"})
    ).status_code == 422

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
        f"/v1/docs/{did}", headers=AUTH, json={"content": {"values": {text_key: marker}}}
    )
    assert r.status_code == 200 and r.json()["doc"]["content"]["values"][text_key] == marker
    bad = await client.put(
        f"/v1/docs/{did}", headers=AUTH, json={"content": {"values": {"no_such_item": "x"}}}
    )
    assert bad.status_code == 422  # 서식에 없는 항목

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
                ("PUT", f"/v1/docs/{did}", {"title": "남이 고침"}),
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


async def test_doc_access_hook_lets_an_extension_share_read_only(app):
    """C1 공유가 꽂을 자리 — `ctx.doc_access` 가 허락한 문서는 다른 사람도 읽지만 고칠 수는 없다."""
    ctx = app.state.api_context
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        pid = await _project(a, ha)
        did = (
            await a.post(
                f"/v1/projects/{pid}/docs", headers=ha, json={"kind": "report", "title": "공유"}
            )
        ).json()["doc"]["id"]
        assert (await b.get(f"/v1/docs/{did}")).status_code == 404
        ctx.doc_access.append(lambda doc, who: doc.id == did and who.kind == "staff")
        assert (await b.get(f"/v1/docs/{did}")).json()["doc"]["title"] == "공유"
        assert (await b.get(f"/v1/docs/{did}/versions")).status_code == 200
        r = await b.put(f"/v1/docs/{did}", json={"title": "받은 사람이 고침"}, headers=hb)
        assert r.status_code == 404
        assert (await b.delete(f"/v1/docs/{did}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/projects/{pid}")).status_code == 404  # 과제는 열리지 않는다


async def test_deadline_sources_and_enrichers_extend_the_project_response(app):
    """B3 기한·B4 예상 성과가 꽂을 자리 — 과제 응답의 기한에 합쳐지고, 칸이 더해진다."""
    from rra.domain.models.project import Deadline

    ctx = app.state.api_context
    async with client_for(app) as c:
        pid = (
            await c.post(
                "/v1/projects", headers=AUTH, json={"title": "기한", "due_on": "2027-03-01"}
            )
        ).json()["project"]["id"]
        kickoff = Deadline(
            key="kickoff", label="착수 보고", date=date(2027, 1, 20), basis="세칙 제27조"
        )
        ctx.deadline_sources.append(lambda project, today: [kickoff] if project.due_on else [])
        ctx.project_enrichers.append(
            lambda project, who: {"outcomes": {"count": 2, "by": who.kind}}
        )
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

        # 이미 있는 칸·기한 key 와 겹치면 조용히 덮지 않고 오류로 드러난다
        ctx.project_enrichers.append(lambda project, who: {"title": "덮어쓰기"})
        with pytest.raises(ValueError, match="이미 있는 칸"):
            await c.get(f"/v1/projects/{pid}", headers=AUTH)
        ctx.project_enrichers.pop()
        ctx.deadline_sources.append(lambda project, today: [kickoff])
        with pytest.raises(ValueError, match="기한 key 가 겹칩니다"):
            await c.get(f"/v1/projects/{pid}", headers=AUTH)


# ── 본문 상한 ───────────────────────────────────────────────
async def test_doc_save_allows_up_to_the_configured_size(tmp_path):
    app = make_app(tmp_path, projects_yaml="max_doc_bytes: 200000\n")
    async with client_for(app) as c:
        pid = await _project(c)
        did = (
            await c.post(f"/v1/projects/{pid}/docs", headers=AUTH, json={"kind": "report"})
        ).json()["doc"]["id"]
        big = {"content": {"text": "가" * 50_000}}  # 약 150 KB — 기본 상한(64 KB)보다 크다
        r = await c.put(f"/v1/docs/{did}", headers=AUTH, json=big)
        assert r.status_code == 200 and r.json()["saved"] is True
        r = await c.post(f"/v1/projects/{pid}/docs", headers=AUTH, json={"kind": "report", **big})
        assert r.status_code == 201
        huge = {"content": {"text": "가" * 80_000}}  # 약 240 KB — 설정한 상한을 넘는다
        r = await c.put(f"/v1/docs/{did}", headers=AUTH, json=huge)
        assert r.status_code == 413 and r.json()["code"] == "doc_too_large"
        # 다른 경로의 상한은 그대로다
        r = await c.patch(f"/v1/projects/{pid}", headers=AUTH, json={"title": "가" * 50_000})
        assert r.status_code == 413 and "code" not in r.json()


# ── 스위치 off ──────────────────────────────────────────────
async def test_switch_off_hides_every_path_and_reports_false(tmp_path):
    app = make_app(tmp_path, projects_yaml="enabled: false\n")
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"] == {"projects": False}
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
