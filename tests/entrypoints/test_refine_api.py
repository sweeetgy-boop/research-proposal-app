"""문서 다듬기 REST (ADR 0099) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.
자료는 모두 지어낸 것이다(시험 안에서 만든 가짜 제안서 HWPX, 시험용 양식
`tests/fixtures/hwpx/proposal_form_like.hwpx`).
"""

from __future__ import annotations

import io
import re
import shutil
import zipfile
from pathlib import Path

import pytest

from rra.adapters.fake.refine import INVENTED
from rra.domain.rules import guest_cap
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_app,
    make_settings,
    staff,
)
from tests.fakes_feasibility import zip_bomb, zip_slip
from tests.fakes_refine import REFINE_LINES, SHUFFLED_LINES, refine_hwpx

ROOT = Path(__file__).parents[2]
FORM_LIKE = ROOT / "tests" / "fixtures" / "hwpx" / "proposal_form_like.hwpx"
OCTET = {"content-type": "application/octet-stream"}
ROUTES = {
    ("POST", "/v1/refine/files"),
    ("GET", "/v1/refine"),
    ("GET", "/v1/refine/{doc_id}"),
    ("POST", "/v1/refine/{doc_id}/ai/draft"),
    ("PUT", "/v1/refine/{doc_id}/decisions"),
    ("GET", "/v1/refine/{doc_id}/hwpx"),
}


def app_with(tmp_path, *, refine_yaml: str | None = None, template: bool = False):
    settings = make_settings(tmp_path)
    if refine_yaml is not None:
        (settings.config_dir / "refine.yaml").write_text(refine_yaml, encoding="utf-8")
    if template:  # 시험용 양식 (실제 양식이 아니다 — 같은 짜임의 지어낸 것)
        shutil.copyfile(FORM_LIKE, settings.config_dir / "templates" / "proposal_korail.hwpx")
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        yield c


async def upload(c, h, data=None, query: str = ""):
    return await c.post(
        f"/v1/refine/files{query}",
        headers={**h, **OCTET},
        content=refine_hwpx() if data is None else data,
    )


def items_of(view) -> dict:
    return {it["key"]: it for it in view["items"]}


def hwpx_text(data: bytes) -> str:
    z = zipfile.ZipFile(io.BytesIO(data))
    xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("Contents/section"))
    return " ".join(re.findall(r"<hp:t>([^<]*)</hp:t>", re.sub(r"<hp:lineBreak/>", " ", xml)))


# ── 경로·분류 ───────────────────────────────────────────
async def test_routes_and_post_classification(tmp_path):
    app = make_app(tmp_path)
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/refine")
    }
    assert found == ROUTES
    assert guest_cap.is_ai_call("POST", "/v1/refine/d-aaaaaaaaaaaa/ai/draft")
    assert guest_cap.is_plain_post("/v1/refine/files")
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["refine"] is True


async def test_switch_off_is_404_everywhere(tmp_path):
    app = app_with(tmp_path, refine_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["refine"] is False
        for method, path in ROUTES:
            path = path.replace("{doc_id}", "d-aaaaaaaaaaaa")
            r = await c.request(method, path, headers=h, json={})
            assert r.status_code == 404, path


# ── 올리기 → 점검 → 초안 → 결정 → 한글 파일 ──────────────
async def test_full_flow_staff(client):
    h = await staff(client)
    r = await upload(client, h)
    assert r.status_code == 201, r.text
    view = r.json()
    did = view["doc"]["doc_id"]
    its = items_of(view)
    assert its["method"]["problems"][0]["kind"] == "missing"
    assert its["method"]["guide"].startswith("이 항목에 들어갈 내용:")
    assert [p["kind"] for p in its["tech_importance"]["problems"]] == ["grounds"]
    assert its["task_type"]["problems"][0]["kind"] == "format"
    assert its["task_type"]["original_shown"] == ["응용연구", "개발연구"]
    assert "proposer_name" not in its and "seal" not in its
    assert view["counts"]["missing"] >= 2 and view["draft"] is None
    assert "연구 방법 및 주요내용" in view["not_found"]
    # 원문 파일은 작업 문서의 files/
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    assert doc["files"] == ["original.hwpx"] and doc["kind"] == "refined_proposal"
    original = doc["content"]["original"]

    # AI 보완 초안 — 문제 항목만, 지어낸 수치 문장은 버림, 빠진 항목은 빈칸
    r = await client.post(f"/v1/refine/{did}/ai/draft", headers=h)
    assert r.status_code == 200, r.text
    view = r.json()
    its = items_of(view)
    assert view["draft"]["status"] == "ok" and view["draft"]["dropped"] == 1
    assert its["objective"]["draft"] == ["배수 상태를 미리 알아내는 방법을 개발함."]
    assert its["method"]["draft"] is None and its["method"]["final"] == []
    assert all(INVENTED not in str(it["draft"]) for it in view["items"])

    # 받아들이기 하나, 직접 고치기 하나, 원문 유지 하나
    r = await client.put(
        f"/v1/refine/{did}/decisions",
        headers=h,
        json={
            "base_version": view["doc"]["version"],
            "decisions": {
                "objective": {"choice": "accept"},
                "method": {"choice": "edit", "value": ["현장 조사 뒤 시험 구간에 센서를 둠."]},
                "tech_importance": {"choice": "keep"},
            },
        },
    )
    assert r.status_code == 200, r.text
    its = items_of(r.json())
    assert its["objective"]["decision"] == "accept"
    assert its["objective"]["final"] == ["배수 상태를 미리 알아내는 방법을 개발함."]
    assert its["method"]["final"] == ["현장 조사 뒤 시험 구간에 센서를 둠."]
    assert its["policy_importance"]["final"] == ["안전 관리를 강화해야 한다."]  # 결정 없음 → 원문
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    assert doc["content"]["original"] == original  # 원문은 바뀌지 않는다

    # 한글 파일 — 받아들인 글만, 개인정보·제안일자 빈칸
    r = await client.get(f"/v1/refine/{did}/hwpx", headers=h)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    text = hwpx_text(r.content)
    assert "배수 상태를 미리 알아내는 방법을 개발함." in text
    assert "배수 상태를 미리 알아내는 방법을 개발한다." not in text
    assert "현장 조사 뒤 시험 구간에 센서를 둠." in text
    assert "안전 관리를 강화해야 한다." in text
    assert "2026" not in text  # 제안일자를 렌더 날짜로 채우지 않는다
    assert INVENTED not in text

    listed = (await client.get("/v1/refine", headers=h)).json()["docs"]
    assert [d["doc_id"] for d in listed] == [did] and listed[0]["counts"]["accepted"] == 1


async def test_template_mode_fills_the_form_and_leaves_personal_cells_blank(tmp_path):
    async with client_for(app_with(tmp_path, template=True)) as c:
        h = await guest(c)  # 공용 계정도 자기 문서는 다듬는다
        view = (await upload(c, h)).json()
        did = view["doc"]["doc_id"]
        assert view["render_mode"] == "template"
        view = (await c.post(f"/v1/refine/{did}/ai/draft", headers=h)).json()
        await c.put(
            f"/v1/refine/{did}/decisions",
            headers=h,
            json={
                "base_version": view["doc"]["version"],
                "decisions": {"objective": {"choice": "accept"}},
            },
        )
        r = await c.get(f"/v1/refine/{did}/hwpx", headers=h)
        assert r.status_code == 200
        text = hwpx_text(r.content)
        assert "○ 배수 상태를 미리 알아내는 방법을 개발함." in text
        assert "응용연구(  ○  ), 개발연구(  ○  )" in text  # 원문 표시 그대로(고치지 않았다)
        assert "{{" not in text
        assert re.search(r"20\s+\.\s+\.\s+\.", text)  # 제안일자는 양식의 빈칸 그대로


async def test_shuffled_order_reads_the_same(client):
    h = await staff(client)
    a = items_of((await upload(client, h)).json())
    b = items_of((await upload(client, h, refine_hwpx(SHUFFLED_LINES))).json())
    assert {k: v["original"] for k, v in a.items()} == {k: v["original"] for k, v in b.items()}


# ── 올리기 거절 ─────────────────────────────────────────
async def test_bad_files_are_refused_without_a_doc(client):
    from tests.domain.test_proposal_values_rules import BLANK_FORM

    h = await staff(client)
    broken = refine_hwpx()[:200]  # 깨진 zip
    cases = [
        (b"%PDF-1.7 fake", "HWPX"),
        (b"", "빈 파일"),
        (broken, "한/글"),
        (refine_hwpx(BLANK_FORM), "제안서 항목을 찾지 못했습니다"),
        (zip_slip(), "안전하지 않아"),
        (zip_bomb(), "너무 크거나"),
    ]
    for data, words in cases:
        r = await upload(client, h, data)
        assert r.status_code == 422, (words, r.text)
        assert words in r.json()["detail"]
    assert (await client.get("/v1/refine", headers=h)).json()["docs"] == []


async def test_file_size_limit(tmp_path):
    app = app_with(tmp_path, refine_yaml="enabled: true\nmax_upload_bytes: 2048\n")
    async with client_for(app) as c:
        h = await staff(c)
        r = await upload(c, h, refine_hwpx() + b"\0" * 4096)
        assert r.status_code in (413, 422)
        assert (await c.get("/v1/refine", headers=h)).json()["docs"] == []


# ── 권한 ────────────────────────────────────────────────
async def test_other_peoples_docs_and_projects_are_404(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        did = (await upload(a, ha)).json()["doc"]["doc_id"]
        for method, path in ROUTES - {("POST", "/v1/refine/files"), ("GET", "/v1/refine")}:
            r = await b.request(
                method,
                path.replace("{doc_id}", did),
                headers=hb,
                json={"base_version": 1, "decisions": {}},
            )
            assert r.status_code == 404, path
        assert (await b.get("/v1/refine", headers=hb)).json()["docs"] == []
        r = await upload(b, hb, query="?project_id=p-aaaaaaaaaaaa")
        assert r.status_code == 404
        # 관리자(토큰)는 소유자를 찾아 연다
        assert (await a.get(f"/v1/refine/{did}", headers=AUTH)).status_code == 200


async def test_attach_to_own_project(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", headers=h, json={"title": "시험 과제"})).json()[
        "project"
    ]["id"]
    view = (await upload(client, h, query=f"?project_id={pid}")).json()
    assert view["doc"]["project"]["id"] == pid
    project = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]
    assert any(d["kind"] == "refined_proposal" for d in project["documents"])


async def test_other_doc_kinds_are_404_here(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", headers=h, json={"title": "시험 과제"})).json()[
        "project"
    ]["id"]
    other = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "report", "title": "보고", "content": {}},
    )
    assert other.status_code == 201, other.text
    oid = other.json()["doc"]["id"]
    assert (await client.get(f"/v1/refine/{oid}", headers=h)).status_code == 404


# ── 결정 검사 ───────────────────────────────────────────
async def test_decisions_are_validated(client):
    h = await staff(client)
    view = (await upload(client, h)).json()
    did, version = view["doc"]["doc_id"], view["doc"]["version"]
    url = f"/v1/refine/{did}/decisions"
    r = await client.put(
        url,
        headers=h,
        json={"base_version": version, "decisions": {"objective": {"choice": "accept"}}},
    )
    assert r.status_code == 422 and "초안" in r.json()["detail"]  # 초안 받기 전
    bad = {"task_type": {"choice": "edit", "value": ["basic", "applied"]}}
    r = await client.put(url, headers=h, json={"base_version": version, "decisions": bad})
    assert r.status_code == 422
    r = await client.put(
        url, headers=h, json={"base_version": version, "decisions": {"seal": {"choice": "keep"}}}
    )
    assert r.status_code == 422
    ok = {"task_type": {"choice": "edit", "value": ["applied"]}}
    r = await client.put(url, headers=h, json={"base_version": version, "decisions": ok})
    assert r.status_code == 200 and items_of(r.json())["task_type"]["final"] == ["applied"]
    r = await client.put(url, headers=h, json={"base_version": version, "decisions": ok})
    assert r.status_code == 409  # 옛 버전으로 저장


async def test_ai_failure_keeps_the_rule_check(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        did = (await upload(c, h)).json()["doc"]["doc_id"]
        desk = app.state.api_context.services["refine"]

        class Broken:
            async def ask(self, *a, **k):
                raise RuntimeError("down")

        desk.ask = Broken()
        r = await c.post(f"/v1/refine/{did}/ai/draft", headers=h)
        assert r.status_code == 200
        view = r.json()
        assert view["draft"]["status"] == "failed" and view["draft"]["reason"]
        assert all(it["draft"] is None for it in view["items"])
        assert items_of(view)["method"]["problems"]  # 규칙 점검 결과는 그대로


# ── 공용 문서 경로 저장 규칙 ────────────────────────────
async def test_shared_doc_routes_follow_the_feature_rules(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", headers=h, json={"title": "시험 과제"})).json()[
        "project"
    ]["id"]
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "refined_proposal", "title": "직접", "content": {}},
    )
    assert r.status_code == 422 and "화면에서" in r.json()["detail"]
    did = (await upload(client, h, query=f"?project_id={pid}")).json()["doc"]["doc_id"]
    await client.post(f"/v1/refine/{did}/ai/draft", headers=h)
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    content = doc["content"]
    tampered = {
        **content,
        "original": {**content["original"], "title": "바꾼 과제명"},
        "draft": None,
        "decisions": {"objective": {"choice": "accept"}},
    }
    r = await client.put(
        f"/v1/docs/{did}", headers=h, json={"base_version": doc["version"], "content": tampered}
    )
    assert r.status_code == 200, r.text
    saved = r.json()["doc"]["content"]
    assert saved["original"] == content["original"] and saved["draft"] == content["draft"]
    assert saved["final"]["objective"] == ["배수 상태를 미리 알아내는 방법을 개발함."]


async def test_shared_doc_routes_refuse_this_kind_when_the_feature_is_off(tmp_path):
    app = app_with(tmp_path, refine_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        pid = (await c.post("/v1/projects", headers=h, json={"title": "시험 과제"})).json()[
            "project"
        ]["id"]
        r = await c.post(
            f"/v1/projects/{pid}/docs",
            headers=h,
            json={"kind": "refined_proposal", "title": "직접", "content": {}},
        )
        assert r.status_code == 422


def test_example_lines_are_made_up():
    assert all("철도연구원" not in line for line in REFINE_LINES)


async def test_unclear_choice_is_shown_as_a_format_problem(client):
    h = await staff(client)
    lines = [
        "다. 과제유형(해당사항에 체크) : 기초연구, 응용연구, 개발연구"
        if ln.startswith("다. 과제유형")
        else ln
        for ln in REFINE_LINES
    ]
    view = (await upload(client, h, refine_hwpx(lines))).json()
    task = items_of(view)["task_type"]
    assert task["original"] == []
    assert any("알아보지 못했습니다" in p["text"] for p in task["problems"])
    doc = (await client.get(f"/v1/docs/{view['doc']['doc_id']}", headers=h)).json()["doc"]
    assert doc["content"]["unclear"] == {"task_type": "no_mark"}
