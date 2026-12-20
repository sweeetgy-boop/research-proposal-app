"""보고회 발표자료 초안 REST (ADR 0105) — 가짜 모드 앱(build_api). 실제 포트·외부 호출 없음.

경로·분류(`/ai/`), 로그인 필요, 스위치 off 404·features false·공용 경로 거절, 남의 과제·문서 404,
착수보고회 = 세칙 제27조 제1항 순서, 지어낸 수치 글머리 버림, 결과 없는 슬라이드 자리 표시, 발표자
칸 빈칸, 글머리 고치기(근거 없는 새 수치 422·base_version 충돌 409), PPTX 내려받기, 공용 경로 저장
규칙, 응답에 내부 번호 없음. 자료는 모두 지어낸 것이다.
"""

from __future__ import annotations

import io
import json

import pytest

from rra.domain.models.slides import KICKOFF_ITEMS, NO_CONTENT, NO_RESULTS
from rra.domain.rules import guest_cap
from rra.domain.rules.doc_refs import DOC_ID
from tests.entrypoints.test_projects_api import (
    TODAY,
    client_for,
    guest,
    make_settings,
    new_run,
    staff,
)

ROUTES = {
    ("POST", "/v1/slides/ai/draft"),
    ("GET", "/v1/slides/{doc_id}"),
    ("PUT", "/v1/slides/{doc_id}"),
    ("GET", "/v1/slides/{doc_id}/pptx"),
}
REPORT_VALUES = {
    "project_title": "가상 선로 배수 감시 연구",
    "period": "2027.1.1 ~ 2027.12.31",
    "goal": ["배수로 막힘을 영상으로 감지하는 시험 장치를 만든다."],
    "main_content": ["시험 구간 두 곳에 카메라를 달아 영상을 모았다."],
    "results": ["시험 장치의 막힘 감지 정확도는 91%였다."],
    "fund_total": "120,000",
}


def build(tmp_path, *, slides_yaml: str | None = None):
    from rra.composition import build_api

    settings = make_settings(tmp_path)
    if slides_yaml is not None:
        (settings.config_dir / "slides.yaml").write_text(slides_yaml, encoding="utf-8")
    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def app(tmp_path):
    return build(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


def no_internal_ids(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False)
    assert not DOC_ID.search(text), DOC_ID.search(text)
    assert "elsewhere-9" not in text and "period_scope-1" not in text  # 근거 표식도 나가지 않는다


async def project_of(c, headers, rid) -> str:
    r = await c.get(f"/v1/runs/{rid}/project", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"]


async def draft(c, headers, pid, kind="kickoff") -> dict:
    r = await c.post("/v1/slides/ai/draft", json={"project_id": pid, "kind": kind}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()["slides"]


# ── 경로·분류·스위치 ─────────────────────────────────────
async def test_routes_and_post_classification(app):
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/slides")
    }
    assert found == ROUTES
    assert guest_cap.is_ai_call("POST", "/v1/slides/ai/draft")
    ctx = app.state.api_context
    assert "slides" not in ctx.daily_job_fns  # 예약·하루 일 없음
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["slides"] is True


async def test_login_required(client):
    assert (await client.get("/v1/slides/d-abcdefabcdef")).status_code == 401
    r = await client.post("/v1/slides/ai/draft", json={"project_id": "p-x", "kind": "kickoff"})
    assert r.status_code in (401, 403)


async def test_switch_off_is_404_and_shared_paths_refuse_the_kind(tmp_path):
    app = build(tmp_path, slides_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["slides"] is False
        for method, path in ROUTES:
            r = await c.request(method, path.replace("{doc_id}", "d-abc"), headers=h, json={})
            assert r.status_code == 404, path
        rid = await new_run(c, h)
        pid = await project_of(c, h, rid)
        r = await c.post(
            f"/v1/projects/{pid}/docs",
            headers=h,
            json={"kind": "slides", "title": "직접", "content": {"slides": []}},
        )
        assert r.status_code == 422


# ── 착수보고회: 제안서만 있는 과제 ───────────────────────
async def test_kickoff_from_proposal_follows_article_27_order(client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await draft(client, h, pid)
    assert view["meeting_label"] == "착수보고회" and view["project_id"] == pid
    titles = [s["title"] for s in view["slides"]]
    assert titles[:4] == [t for _, t in KICKOFF_ITEMS]  # 세칙 제27조 제1항 순서
    assert "제27조" in view["basis_note"] and view["order_note"].startswith("세칙 제27조")
    assert view["notice"] == "초안 — 내용을 확인한 뒤 쓰십시오"
    assert [p["value"] for p in view["presenter"]] == ["", ""]  # 발표자·부서 빈칸
    by_key = {s["key"]: s for s in view["slides"]}
    # 제안서의 연구 방법이 근거 — AI 요약 글머리가 있고 근거 항목 이름이 보인다
    method = by_key["method"]
    assert method["bullets"] and method["bullets"][0]["origin"] == "ai"
    assert method["basis"][0] == {"source_label": "제안서", "title": "연구 방법 및 주요내용"}
    # 관계부서 협조 — 문서(연구계획서)에 없으니 자리 표시
    assert by_key["cooperation"]["placeholder"] == NO_CONTENT
    assert not by_key["cooperation"]["bullets"]
    assert view["placeholders"] >= 1
    # 가짜 AI 가 섞은 지어낸 수치·밖 근거 글머리는 버려진다
    text = json.dumps(view["slides"], ensure_ascii=False)
    assert "37%" not in text
    assert view["dropped"] >= 2 and "문서에 없는 수치" in view["dropped_notice"]
    no_internal_ids(view)
    # 과제 폴더에 문서가 달린다
    project = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]
    assert any(d["kind"] == "slides" for d in project["documents"])


async def test_interim_without_report_shows_result_placeholders(client):
    h = await guest(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await draft(client, h, pid, "interim")
    assert view["order_note"] == "규정에 정한 순서 없음 — 앱의 구성"
    by_key = {s["key"]: s for s in view["slides"]}
    assert [s["key"] for s in view["slides"]][:4] == ["purpose", "progress", "results", "next"]
    assert by_key["results"]["placeholder"] == NO_RESULTS
    assert by_key["progress"]["placeholder"] == NO_RESULTS
    assert by_key["purpose"]["bullets"]  # 제안서의 연구목적
    assert "91%" not in json.dumps(view, ensure_ascii=False)


async def test_final_with_report_uses_document_values(client):
    h = await staff(client)
    r = await client.post("/v1/projects", headers=h, json={"title": "가상 과제"})
    pid = r.json()["project"]["id"]
    r = await client.post(
        f"/v1/projects/{pid}/docs",
        headers=h,
        json={"kind": "report", "form_id": "bylaw_annex06", "content": {"values": REPORT_VALUES}},
    )
    assert r.status_code == 201, r.text
    view = await draft(client, h, pid, "final")
    assert view["cover"]["title"] == "가상 선로 배수 감시 연구"
    by_key = {s["key"]: s for s in view["slides"]}
    results = by_key["results"]
    assert not results["placeholder"] and results["bullets"]
    assert results["basis"][0]["source_label"] == "연구완료(중간) 보고서"
    budget = by_key["budget"]  # 연구개발비 표 — 문서 값 그대로
    assert budget["extra"] and budget["table"]["rows"] == [["합계", "120,000"]]


async def test_no_documents_is_422(client):
    h = await staff(client)
    pid = (await client.post("/v1/projects", headers=h, json={"title": "빈 과제"})).json()[
        "project"
    ]["id"]
    r = await client.post(
        "/v1/slides/ai/draft", headers=h, json={"project_id": pid, "kind": "kickoff"}
    )
    assert r.status_code == 422 and "문서가 아직 없습니다" in r.json()["detail"]
    r = await client.post("/v1/slides/ai/draft", headers=h, json={"project_id": pid, "kind": "x"})
    assert r.status_code == 422


# ── 고치기·내려받기 ──────────────────────────────────────
async def test_edit_bullets_rules_and_pptx(client):
    from pptx import Presentation

    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await draft(client, h, pid)
    did, version = view["doc_id"], view["version"]
    method = next(s for s in view["slides"] if s["key"] == "method")
    keep = method["bullets"][0]["text"]

    # 근거 없는 새 수치는 거절
    r = await client.put(
        f"/v1/slides/{did}",
        headers=h,
        json={
            "base_version": version,
            "slides": [{"key": "method", "bullets": [keep, "처리 시간 40% 단축"]}],
        },
    )
    assert r.status_code == 422 and "40%" in r.json()["detail"]
    # 모르는 슬라이드 422, 충돌 409
    r = await client.put(
        f"/v1/slides/{did}",
        headers=h,
        json={"base_version": version, "slides": [{"key": "zz", "bullets": []}]},
    )
    assert r.status_code == 422
    r = await client.put(
        f"/v1/slides/{did}", headers=h, json={"base_version": version + 5, "slides": []}
    )
    assert r.status_code == 409
    # 수치 없는 고침은 저장 — 출처는 직접 고침, 그대로 둔 글머리는 AI 요약
    r = await client.put(
        f"/v1/slides/{did}",
        headers=h,
        json={
            "base_version": version,
            "slides": [
                {"key": "method", "bullets": [keep, "현장 담당 부서와 함께 시험한다"]},
                {"key": "cooperation", "bullets": ["시험 구간 출입 협조 <&>"]},
            ],
        },
    )
    assert r.status_code == 200, r.text
    saved = r.json()
    assert saved["saved"] and saved["slides"]["version"] == version + 1
    slides = {s["key"]: s for s in saved["slides"]["slides"]}
    assert [b["origin"] for b in slides["method"]["bullets"]] == ["ai", "user"]
    assert slides["cooperation"]["bullets"][0]["origin_label"] == "직접 고침"

    # PPTX — 다시 열어 슬라이드 수·제목 순서·글머리 확인
    r = await client.get(f"/v1/slides/{did}/pptx", headers=h)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
    assert ".pptx" in r.headers["content-disposition"]
    prs = Presentation(io.BytesIO(r.content))
    titles = [s.shapes.title.text for s in prs.slides]
    assert len(titles) == 1 + len(saved["slides"]["slides"])
    assert titles[1:5] == [t for _, t in KICKOFF_ITEMS]
    body = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "현장 담당 부서와 함께 시험한다" in body and "시험 구간 출입 협조 <&>" in body
    assert "초안 — 내용을 확인한 뒤 쓰십시오" in body and "37%" not in body


async def test_shared_path_guard(client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await draft(client, h, pid)
    did = view["doc_id"]
    doc = (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
    content = doc["content"]
    # 공용 경로로 슬라이드 구성·근거를 바꾸려 해도 글머리만 반영된다
    hacked = json.loads(json.dumps(content))
    hacked["slides"][0]["title"] = "바꾼 제목"
    hacked["slides"][0]["bullets"] = [{"text": "공용 경로로 고친 글머리"}]
    r = await client.put(
        f"/v1/docs/{did}", headers=h, json={"base_version": doc["version"], "content": hacked}
    )
    assert r.status_code == 200, r.text
    got = (await client.get(f"/v1/slides/{did}", headers=h)).json()["slides"]
    assert got["slides"][0]["title"] == "연구기간 및 연구범위"
    assert got["slides"][0]["bullets"][0]["text"] == "공용 경로로 고친 글머리"
    hacked["slides"][0]["bullets"] = [{"text": "공용 경로 25건"}]
    r = await client.put(
        f"/v1/docs/{did}", headers=h, json={"base_version": got["version"], "content": hacked}
    )
    assert r.status_code == 422


async def test_others_cannot_see_or_touch(app):
    async with client_for(app) as a, client_for(app) as b:
        ha = await staff(a, "E2E-0001")
        hb = await staff(b, "E2E-0002")
        rid = await new_run(a, ha)
        pid = await project_of(a, ha, rid)
        view = await draft(a, ha, pid)
        did = view["doc_id"]
        assert (await b.get(f"/v1/slides/{did}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/slides/{did}/pptx", headers=hb)).status_code == 404
        r = await b.put(f"/v1/slides/{did}", headers=hb, json={"base_version": 1, "slides": []})
        assert r.status_code == 404
        r = await b.post(
            "/v1/slides/ai/draft", headers=hb, json={"project_id": pid, "kind": "kickoff"}
        )
        assert r.status_code == 404
        # 발표자료가 아닌 문서는 이 경로로 열리지 않는다
        r = await a.post(
            f"/v1/projects/{pid}/docs",
            headers=ha,
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "content": {"values": REPORT_VALUES},
            },
        )
        other = r.json()["doc"]["id"]
        assert (await a.get(f"/v1/slides/{other}", headers=ha)).status_code == 404


async def test_pptx_without_the_library_is_503_and_says_tell_the_admin(client, monkeypatch, caplog):
    """python-pptx 가 없으면 '잠시 뒤 다시'(409)가 아니라 503 '관리자에게 알려 주십시오'."""
    import logging
    import sys

    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    did = (await draft(client, h, pid))["doc_id"]
    monkeypatch.setitem(sys.modules, "pptx", None)  # import pptx → ImportError
    with caplog.at_level(logging.WARNING, logger="rra.api.slides"):
        r = await client.get(f"/v1/slides/{did}/pptx", headers=h)
    assert r.status_code == 503
    detail = r.json()["detail"]
    assert detail == "발표자료 파일 기능이 아직 준비되지 않았습니다 — 관리자에게 알려 주십시오."
    assert "다시 시도" not in detail and "pptx" not in detail.lower()
    logs = [rec.getMessage() for rec in caplog.records if rec.name == "rra.api.slides"]
    assert logs == ["api.slides.renderer_unavailable"]  # 일어난 일만


async def test_pptx_render_failure_is_still_409(client, monkeypatch):
    from rra.adapters.rendering.slides_pptx import PptxSlidesRenderer

    def broken(self, prs, deck):
        raise RuntimeError("그리다 실패")

    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    did = (await draft(client, h, pid))["doc_id"]
    monkeypatch.setattr(PptxSlidesRenderer, "_cover", broken)
    r = await client.get(f"/v1/slides/{did}/pptx", headers=h)
    assert r.status_code == 409 and "잠시 뒤 다시 시도" in r.json()["detail"]
