"""제안서 검토 = 연구과제 타당성 검토서 REST (ADR 0094) — 가짜 모드 앱(build_api). 실제 포트는 열지
않는다. 사번 전용(공용 계정 403), 남의 제안서·문서 404, 자가 점검 응답에 등급 칸 없음, 한글 파일의
확정 등급 칸은 빈칸(정리본 모드 + 시험용 가짜 원본), 올린 HWPX, 스위치 off. 자료는 모두 지어낸
것이다.
"""

from __future__ import annotations

import pytest

from rra.domain.rules import guest_cap
from tests.adapters.test_form_fill_registry import _review_form
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_app,
    make_settings,
    new_run,
    staff,
)
from tests.fakes_feasibility import proposal_hwpx
from tests.form_helpers import body_paragraphs, tables

GRADE_KEYS = {"suggested_grade", "grade_reason", "grade_basis"}
ROUTES = {
    ("POST", "/v1/feasibility/files"),
    ("POST", "/v1/feasibility/ai/review"),
    ("POST", "/v1/feasibility/ai/self-check"),
    ("GET", "/v1/feasibility"),
}


def keys_of(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_of(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_of(v)}
    return set()


def app_with(tmp_path, *, feasibility_yaml: str | None = None, original: bool = False):
    settings = make_settings(tmp_path)
    if feasibility_yaml is not None:
        (settings.config_dir / "feasibility.yaml").write_text(feasibility_yaml, encoding="utf-8")
    if original:  # 시험용 가짜 원본 (실제 양식이 아니다 — 같은 짜임의 지어낸 것)
        templates = settings.data_dir / "templates"
        templates.mkdir(parents=True, exist_ok=True)
        (templates / "standard_annex02_original.hwpx").write_bytes(_review_form())
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        yield c


# ── 경로·분류 ───────────────────────────────────────────
async def test_routes_and_post_classification(tmp_path):
    app = make_app(tmp_path)
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/feasibility")
    }
    assert found == ROUTES
    assert guest_cap.is_ai_call("POST", "/v1/feasibility/ai/review")
    assert guest_cap.is_ai_call("POST", "/v1/feasibility/ai/self-check")
    assert guest_cap.is_plain_post("/v1/feasibility/files")
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["feasibility"] is True


async def test_switch_off_is_404_everywhere(tmp_path):
    app = app_with(tmp_path, feasibility_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["feasibility"] is False
        for method, path in ROUTES:
            r = await c.request(method, path, headers=h, json={})
            assert r.status_code == 404, path


# ── 권한 ────────────────────────────────────────────────
async def test_guest_is_refused_on_every_path(client):
    h = await guest(client)
    for method, path in ROUTES:
        r = await client.request(method, path, headers=h, json={"run_id": "r-x"})
        assert r.status_code == 403, path
        assert "사번" in r.json()["detail"]


async def test_other_peoples_proposals_and_docs_are_404(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        rid = await new_run(a, ha)
        r = await b.post("/v1/feasibility/ai/review", headers=hb, json={"run_id": rid})
        assert r.status_code == 404
        r = await b.post("/v1/feasibility/ai/self-check", headers=hb, json={"run_id": rid})
        assert r.status_code == 404
        doc_id = (
            await a.post("/v1/feasibility/ai/review", headers=ha, json={"run_id": rid})
        ).json()["doc"]["doc_id"]
        assert (await b.get(f"/v1/docs/{doc_id}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/docs/{doc_id}/hwpx", headers=hb)).status_code == 404
        r = await b.post("/v1/feasibility/ai/review", headers=hb, json={"upload_doc_id": doc_id})
        assert r.status_code == 404
        assert (await b.get("/v1/feasibility", headers=hb)).json()["docs"] == []
        # 관리자(토큰)는 소유자를 찾아 연다 — 제안서와 같은 규칙
        r = await a.post("/v1/feasibility/ai/review", headers=AUTH, json={"run_id": rid})
        assert r.status_code == 201


async def test_review_input_must_name_exactly_one_source(client):
    h = await staff(client)
    for body in ({}, {"run_id": "r-1", "upload_doc_id": "d-aaaaaaaaaaaa"}):
        r = await client.post("/v1/feasibility/ai/review", headers=h, json=body)
        assert r.status_code == 422
    r = await client.post("/v1/feasibility/ai/review", headers=h, json={"run_id": "nope"})
    assert r.status_code == 404


# ── 검토서 ──────────────────────────────────────────────
async def test_review_from_an_app_proposal(client):
    h = await staff(client)
    rid = await new_run(client, h)
    r = await client.post("/v1/feasibility/ai/review", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text
    doc = r.json()["doc"]
    assert doc["kind"] == "feasibility_review" and doc["title"].startswith("타당성 검토서 — ")
    assert doc["project"] is not None  # 그 제안서의 과제에 달린다
    review = r.json()["review"]
    assert review["suggested_grade"] in ("A", "B", "C")  # 참고 제안 (화면에만)
    assert [c["key"] for c in review["criteria"]] == ["scope", "overlap", "method", "practical"]
    assert len(review["required"]) == 6 and review["overlap_status"] == "checked"
    body = (await client.get(f"/v1/docs/{doc['doc_id']}", headers=h)).json()["doc"]
    assert body["form_id"] == "standard_annex02"
    values = body["content"]["values"]
    assert values["grade"] == "" and values["result_reason"] == []
    assert values["project_title"] and values["prior_research"] and values["necessity"]
    project = (await client.get(f"/v1/projects/{doc['project']['id']}", headers=h)).json()
    assert project["project"]["stage"] == "review"  # 검토서가 달린 과제는 '검토' 단계
    listed = (await client.get("/v1/feasibility", headers=h)).json()["docs"]
    assert [d["doc_id"] for d in listed] == [doc["doc_id"]]


async def test_hwpx_from_the_original_keeps_the_grade_cell_blank(tmp_path):
    async with client_for(app_with(tmp_path, original=True)) as c:
        h = await staff(c)
        rid = await new_run(c, h)
        doc_id = (
            await c.post("/v1/feasibility/ai/review", headers=h, json={"run_id": rid})
        ).json()["doc"]["doc_id"]
        r = await c.get(f"/v1/docs/{doc_id}/hwpx", headers=h)
        assert r.status_code == 200 and r.content[:2] == b"PK"
        body = body_paragraphs(r.content)
        assert "□ 검토결과 : ( A / B / C )" in body  # 확정 등급 칸은 손대지 않는다
        head, summary, proposal, validity, cost, result = tables(r.content)
        assert head[0][0].startswith("과제명: ") and len(head[0][0]) > len("과제명: ")
        assert head[1] == ["검토자:", "검토일:", "연락처:"]  # 검토자 칸은 비운다
        assert "유사과제 검색 결과" in validity[0][0]
        # 사유·기타의견 칸은 비어 있다 — 참고 등급·사유를 넣지 않는다
        assert result == [["○ 사유 :\n○ 기타의견 :\n※ 범례\n1. 예시 범례 줄"]]
        text = "\n".join(body) + "\n".join(c for t in tables(r.content) for row in t for c in row)
        assert "참고" not in text and "판단 보류" not in text  # 4개 기준 표·참고 등급은 화면에만


async def test_hwpx_outline_mode_without_the_original(client):
    h = await staff(client)
    rid = await new_run(client, h)
    doc_id = (
        await client.post("/v1/feasibility/ai/review", headers=h, json={"run_id": rid})
    ).json()["doc"]["doc_id"]
    r = await client.get(f"/v1/docs/{doc_id}/hwpx", headers=h)
    assert r.status_code == 200
    rows = [row for t in tables(r.content) for row in t]
    grade = [row for row in rows if row and row[0] == "검토결과 등급"]
    assert grade and grade[0][1] == ""  # 정리본에서도 확정 등급 칸은 빈칸


async def test_edits_go_through_the_shared_doc_route(client):
    h = await staff(client)
    rid = await new_run(client, h)
    doc_id = (
        await client.post("/v1/feasibility/ai/review", headers=h, json={"run_id": rid})
    ).json()["doc"]["doc_id"]
    doc = (await client.get(f"/v1/docs/{doc_id}", headers=h)).json()["doc"]
    content = doc["content"]
    content["values"]["result_reason"] = ["검토자가 쓴 사유."]
    content["values"]["grade"] = "A"  # 확정 등급은 값이 와도 빈칸으로 맞춘다
    r = await client.put(
        f"/v1/docs/{doc_id}",
        headers=h,
        json={"base_version": doc["version"], "content": content},
    )
    assert r.status_code == 200 and r.json()["saved"] is True
    values = r.json()["doc"]["content"]["values"]
    assert values["result_reason"] == ["검토자가 쓴 사유."] and values["grade"] == ""
    stale = await client.put(
        f"/v1/docs/{doc_id}", headers=h, json={"base_version": doc["version"], "content": content}
    )
    assert stale.status_code == 409


# ── 자가 점검 ───────────────────────────────────────────
async def test_self_check_has_no_grade_keys_anywhere(client):
    h = await staff(client)
    rid = await new_run(client, h)
    r = await client.post("/v1/feasibility/ai/self-check", headers=h, json={"run_id": rid})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["doc"]["kind"] == "self_check" and not GRADE_KEYS & keys_of(out)
    check = out["check"]
    assert [c["key"] for c in check["criteria"]] == ["scope", "overlap", "method", "practical"]
    assert [c["key"] for c in check["required"]] == [
        "method",
        "content",
        "necessity",
        "utilization",
        "effects",
        "budget",
    ]
    assert check["advice"]  # 보완 권고 (예산 누락 등)
    stored = (await client.get(f"/v1/docs/{out['doc']['doc_id']}", headers=h)).json()
    assert not GRADE_KEYS & keys_of(stored)
    assert stored["doc"]["form_id"] is None
    r = await client.get(f"/v1/docs/{out['doc']['doc_id']}/hwpx", headers=h)
    assert r.status_code == 409  # 서식 없는 화면 문서


async def test_self_check_staff_only_switch(tmp_path):
    app = app_with(tmp_path, feasibility_yaml="enabled: true\nself_check_staff_only: false\n")
    async with client_for(app) as c:
        h = await guest(c)
        rid = await new_run(c, h)
        r = await c.post("/v1/feasibility/ai/self-check", headers=h, json={"run_id": rid})
        assert r.status_code == 201, r.text
        assert not GRADE_KEYS & keys_of(r.json())
        r = await c.post("/v1/feasibility/ai/review", headers=h, json={"run_id": rid})
        assert r.status_code == 403  # 검토서는 여전히 사번 계정만


# ── 올린 HWPX ───────────────────────────────────────────
async def test_upload_then_review(client):
    h = await staff(client)
    project = (await client.post("/v1/projects", headers=h, json={"title": "시험 과제"})).json()
    pid = project["project"]["id"]
    r = await client.post(
        f"/v1/feasibility/files?project_id={pid}",
        headers={**h, "content-type": "application/octet-stream"},
        content=proposal_hwpx(),
    )
    assert r.status_code == 201, r.text
    out = r.json()
    found = {f["title"]: f["text"] for f in out["found"]}
    assert found["연구과제명"] == "시험 배수 개선 연구"
    assert found["과제유형"] == "응용연구"
    assert "전략방향" in out["not_found"]
    doc_id = out["doc"]["doc_id"]
    assert out["doc"]["reviewed"] is False and out["doc"]["project"]["id"] == pid
    doc = (await client.get(f"/v1/docs/{doc_id}", headers=h)).json()["doc"]
    assert doc["files"] == ["proposal.hwpx"]  # 원문은 작업 문서의 files/
    assert doc["content"]["values"]["project_title"] == "시험 배수 개선 연구"
    r = await client.post("/v1/feasibility/ai/review", headers=h, json={"upload_doc_id": doc_id})
    assert r.status_code == 201, r.text
    assert r.json()["doc"]["doc_id"] == doc_id and r.json()["doc"]["version"] == 2
    review = r.json()["review"]
    assert review["origin"] == "upload" and any("찾지 못한 항목" in n for n in review["notices"])


async def test_upload_refuses_non_hwpx_and_guests(client):
    h = await staff(client)
    for data, words in ((b"%PDF-1.7 fake", "HWPX"), (b"", "빈 파일")):
        r = await client.post(
            "/v1/feasibility/files",
            headers={**h, "content-type": "application/octet-stream"},
            content=data,
        )
        assert r.status_code == 422 and words in r.json()["detail"]
    r = await client.post(
        "/v1/feasibility/files?project_id=p-aaaaaaaaaaaa",
        headers={**h, "content-type": "application/octet-stream"},
        content=proposal_hwpx(),
    )
    assert r.status_code == 404  # 남의 과제·없는 과제
    run_doc = await client.post("/v1/feasibility/ai/review", headers=h, json={"run_id": "r-x"})
    assert run_doc.status_code == 404
