"""보고서 한글 파일 올리기 REST (ADR 0110) — 가짜 모드 앱(build_api). 실제 포트는 열지 않는다.
올리는 파일은 시험 안에서 만든다(앱의 서식 렌더러가 만든 정리본·가짜 양식을 채운 파일). 자료는 모두
지어낸 것이다."""

from __future__ import annotations

import io
import os
import zipfile

import pytest

from rra.adapters.rendering.form_fill import FormFillRenderer
from rra.domain.rules import forms as form_rules
from rra.domain.rules import guest_cap
from rra.domain.rules import report_phase as phase_rules
from tests.entrypoints.test_projects_api import (
    AUTH,
    TODAY,
    client_for,
    guest,
    make_app,
    make_settings,
    staff,
)
from tests.fakes_feasibility import proposal_hwpx, zip_bomb, zip_slip
from tests.fakes_refine import refine_hwpx
from tests.fakes_reports import GUIDE_DETAIL, REPORT_VALUES, edit_text, report_form, report_spec

OCTET = {"content-type": "application/octet-stream"}
ROUTES = {
    ("POST", "/v1/reports/files"),
    ("POST", "/v1/reports/{doc_id}/files"),
    ("GET", "/v1/reports/{doc_id}/upload"),
    ("GET", "/v1/reports/projects/{project_id}/planned"),
}
SPEC = report_spec()
WANT = form_rules.normalize(SPEC, REPORT_VALUES)


def outline_file(values=None) -> bytes:
    """양식 원본이 없는 서버가 내려 주는 항목 정리본(앱의 렌더러가 만든 것)."""
    return FormFillRenderer(None).render(SPEC, REPORT_VALUES if values is None else values)


def app_with(
    tmp_path,
    *,
    reports_yaml: str | None = None,
    original: bool = False,
    projects_yaml: str | None = None,
):
    settings = make_settings(tmp_path, projects_yaml=projects_yaml)
    if reports_yaml is not None:
        (settings.config_dir / "reports.yaml").write_text(reports_yaml, encoding="utf-8")
    if original:  # 가짜 양식을 양식 원본 자리에 (실제 양식이 아니다)
        folder = settings.data_dir / "templates"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / SPEC.original).write_bytes(report_form(SPEC))
    from rra.composition import build_api

    return build_api(settings, sse_poll_sec=0.01, today=lambda: TODAY)


@pytest.fixture
async def client(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        yield c


async def project(c, h, title="보고서 시험 과제") -> str:
    r = await c.post("/v1/projects", json={"title": title}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["project"]["id"]


async def upload(c, h, pid, data=None, phase="interim"):
    params = {"project_id": pid, **({"phase": phase} if phase else {})}
    body = outline_file() if data is None else data
    return await c.post("/v1/reports/files", params=params, headers={**h, **OCTET}, content=body)


async def again(c, h, doc_id, data, **params):
    return await c.post(
        f"/v1/reports/{doc_id}/files", params=params, headers={**h, **OCTET}, content=data
    )


# ── 경로·분류·스위치 ───────────────────────────────────────
async def test_routes_and_post_classification(tmp_path):
    app = make_app(tmp_path)
    found = {
        (m, r.path)
        for r in app.routes
        for m in (getattr(r, "methods", None) or set())
        if getattr(r, "include_in_schema", False) and r.path.startswith("/v1/reports")
    }
    assert found == ROUTES
    # AI 를 부르지 않는다 — 공용 계정의 AI 사용 횟수에 세지 않는다
    assert guest_cap.is_plain_post("/v1/reports/files")
    assert guest_cap.is_plain_post("/v1/reports/d-aaaaaaaaaaaa/files")
    assert not guest_cap.is_ai_call("POST", "/v1/reports/files")
    async with client_for(app) as c:
        assert (await c.get("/healthz")).json()["features"]["reports"] is True


async def test_switch_off_is_404_and_reports_still_open(tmp_path):
    app = app_with(tmp_path, reports_yaml="enabled: false\n")
    async with client_for(app) as c:
        h = await staff(c)
        assert (await c.get("/healthz")).json()["features"]["reports"] is False
        pid = await project(c, h)
        assert (await upload(c, h, pid)).status_code == 404
        assert (await again(c, h, "d-aaaaaaaaaaaa", b"x", base_version=1)).status_code == 404
        assert (await c.get("/v1/reports/d-aaaaaaaaaaaa/upload", headers=h)).status_code == 404
        # 보고서 문서는 과제 폴더의 것이다 — 꺼져도 공용 경로로 만들고 고친다(종전 그대로)
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "title": "중간 보고서",
                "content": {"report_phase": "interim"},
            },
            headers=h,
        )
        assert made.status_code == 201, made.text


# ── 올리기 ─────────────────────────────────────────────────
async def test_upload_makes_a_report_doc_with_the_cells_filled(client):
    h = await staff(client)
    pid = await project(client, h)
    r = await upload(client, h, pid)
    assert r.status_code == 201, r.text
    body = r.json()
    doc, up = body["doc"], body["upload"]
    assert doc["kind"] == "report" and doc["form_id"] == "bylaw_annex06"
    assert doc["title"] == f"중간 보고서 — {REPORT_VALUES['project_title']}"
    assert doc["content"] == {"values": WANT, "report_phase": "interim"}
    assert doc["files"] == ["original.hwpx"] and doc["project"]["id"] == pid
    filled = [s for s in SPEC.sections if not form_rules.is_empty(s, WANT[s.key])]
    assert up["counts"] == {"read": len(filled), "not_read": 0, "too_long": 0, "check": 0}
    assert up["check"] == [] and up["guide_notice"] is None  # 정리본에는 인쇄된 안내 글이 없다
    assert [it["title"] for it in up["read"]] == [s.title for s in filled]
    assert up["phase_notice"] is None and body["saved"] is True
    # 공용 문서 경로가 같은 문서를 연다 — 읽기·고치기는 그 경로 그대로
    got = (await client.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
    assert got["content"] == doc["content"] and got["meta"]["report_upload"]["read"]
    listed = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
    assert [(d["doc_id"], d["kind"]) for d in listed] == [(doc["id"], "report")]
    saved = await client.put(
        f"/v1/docs/{doc['id']}",
        json={
            "base_version": 1,
            "content": {**doc["content"], "values": {**WANT, "goal": ["고친 목표."]}},
        },
        headers=h,
    )
    assert saved.status_code == 200 and saved.json()["doc"]["version"] == 2
    # 붙이기만 한(파일을 올린 적 없는) 보고서는 읽은 결과가 없다
    plain = await client.post(
        f"/v1/projects/{pid}/docs",
        json={"kind": "report", "form_id": "bylaw_annex06", "content": {"report_phase": "final"}},
        headers=h,
    )
    r = await client.get(f"/v1/reports/{plain.json()['doc']['id']}/upload", headers=h)
    assert r.status_code == 200 and r.json() == {"upload": None}


async def test_phase_is_required_and_checked(client):
    h = await staff(client)
    pid = await project(client, h)
    r = await upload(client, h, pid, phase="")
    assert r.status_code == 422 and "중간 보고서인지 완료 보고서인지" in r.json()["detail"]
    r = await upload(client, h, pid, phase="both")
    assert r.status_code == 422 and r.json()["detail"] == phase_rules.BAD_PHASE
    docs = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
    assert docs == []


async def test_file_phase_mismatch_is_a_notice_only(client):
    h = await staff(client)
    pid = await project(client, h)
    data = edit_text(outline_file(), f"{SPEC.number} {SPEC.name}", f"{SPEC.number} 연구완료 보고서")
    r = await upload(client, h, pid, data, phase="interim")
    assert r.status_code == 201, r.text
    assert r.json()["doc"]["content"]["report_phase"] == "interim"  # 고른 대로
    assert "완료 보고서로 표시돼 있습니다" in r.json()["upload"]["phase_notice"]
    same = await upload(client, h, pid, data, phase="final")
    assert same.json()["upload"]["phase_notice"] is None


async def test_refusals_have_plain_messages_and_make_nothing(client):
    h = await staff(client)
    pid = await project(client, h)
    cases = [
        (b"", "빈 파일"),
        (b"plain text", "한글(HWPX) 파일만"),
        (proposal_hwpx(), "연구완료(중간) 보고서 서식이 아닙니다"),
        (outline_file({}), "적힌 내용을 찾지 못했습니다"),
        (zip_slip(), "안전하지 않아"),
        (zip_bomb(), "너무 크거나"),
    ]
    for data, words in cases:
        r = await upload(client, h, pid, data)
        assert r.status_code == 422, (words, r.text)
        assert words in r.json()["detail"]
        assert "bylaw" not in r.text and "blank_form" not in r.text  # 내부 이름이 새지 않는다
    docs = (await client.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
    assert docs == []


async def test_upload_size_limits(tmp_path):
    """`…/files` 규약 — 기본 본문 상한(64 KB)보다 큰 파일도 받고, 기능 상한을 넘으면 거절."""
    big = io.BytesIO(outline_file())
    with zipfile.ZipFile(big, "a") as zf:
        zf.writestr(zipfile.ZipInfo("Preview/pad.bin"), os.urandom(300 * 1024))
    async with client_for(app_with(tmp_path)) as c:
        h = await staff(c)
        pid = await project(c, h)
        r = await upload(c, h, pid, big.getvalue())
        assert r.status_code == 201, r.text
        doc = r.json()["doc"]
        r = await again(c, h, doc["id"], big.getvalue(), base_version=doc["version"])
        assert r.status_code == 200, r.text
    small = app_with(tmp_path / "small", reports_yaml="enabled: true\nmax_upload_bytes: 2048\n")
    async with client_for(small) as c:
        h = await staff(c)
        pid = await project(c, h)
        r = await upload(c, h, pid)
        assert r.status_code == 413 and "너무 크거나" in r.json()["detail"]


# ── 양식 원본이 있는 서버 ──────────────────────────────────
async def test_with_an_original_the_filled_form_round_trips_and_guides_are_dropped(tmp_path):
    app = app_with(tmp_path, original=True)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        # 빈 양식은 읽은 칸이 없다 (안내 글은 값이 아니다)
        r = await upload(c, h, pid, report_form(SPEC))
        assert r.status_code == 422 and "적힌 내용을 찾지 못했습니다" in r.json()["detail"]
        # 앱이 원본을 채워 내려 준 파일 → 다시 올리면 값이 그대로
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "title": "완료 보고서",
                "content": {"values": REPORT_VALUES, "report_phase": "final"},
            },
            headers=h,
        )
        first = made.json()["doc"]
        down = await c.get(f"/v1/docs/{first['id']}/hwpx", headers=h)
        assert down.status_code == 200, down.text
        assert GUIDE_DETAIL[0] not in str(WANT)
        r = await upload(c, h, pid, down.content, phase="final")
        assert r.status_code == 201, r.text
        assert r.json()["doc"]["content"]["values"] == WANT
        assert r.json()["upload"]["counts"]["not_read"] == 0
        assert r.json()["upload"]["guide_notice"] is None  # 안내 글을 걸렀다
        # 한/글에서 한 칸을 고쳐 같은 문서에 다시 올린다
        edited = edit_text(down.content, "막힘을 영상으로 판독한다.", "막힘을 소리로도 판독한다.")
        r = await again(c, h, first["id"], edited, base_version=first["version"])
        assert r.status_code == 200, r.text
        assert r.json()["doc"]["content"]["values"]["goal"] == ["막힘을 소리로도 판독한다."]
        assert r.json()["doc"]["content"]["report_phase"] == "final"


# ── 다시 올리기 ────────────────────────────────────────────
async def test_reupload_needs_the_current_version_and_replaces_values(client):
    h = await staff(client)
    pid = await project(client, h)
    doc = (await upload(client, h, pid)).json()["doc"]
    new_values = {**REPORT_VALUES, "goal": ["다시 올린 목표."], "lead": ""}
    data = outline_file(new_values)
    r = await again(client, h, doc["id"], data)
    assert r.status_code == 422 and "새로 불러온 뒤" in r.json()["detail"]
    r = await again(client, h, doc["id"], data, base_version=9)
    assert r.status_code == 409
    r = await again(client, h, doc["id"], proposal_hwpx(), base_version=1)
    assert r.status_code == 422 and "서식이 아닙니다" in r.json()["detail"]
    kept = (await client.get(f"/v1/docs/{doc['id']}", headers=h)).json()["doc"]
    assert kept["version"] == 1 and kept["content"] == doc["content"]  # 거절은 아무것도 안 바꾼다
    r = await again(client, h, doc["id"], data, base_version=1, phase="final")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["saved"] is True and out["doc"]["version"] == 2
    assert out["doc"]["content"]["values"]["goal"] == ["다시 올린 목표."]
    assert out["doc"]["content"]["values"]["lead"] == ""  # 파일의 값으로 통째로 바뀐다
    assert out["doc"]["content"]["report_phase"] == "final"
    # 읽은 결과는 문서에 남는다 — 화면을 다시 열어도 보인다(고른 종류가 바뀌면 알림도 다시 본다)
    seen = (await client.get(f"/v1/reports/{doc['id']}/upload", headers=h)).json()["upload"]
    assert seen == out["upload"] and seen["counts"]["read"] == out["upload"]["counts"]["read"]
    # 같은 파일을 다시 올리면 새 버전이 생기지 않는다
    same = await again(client, h, doc["id"], data, base_version=2)
    assert same.status_code == 200 and same.json()["saved"] is False
    assert same.json()["doc"]["version"] == 2
    versions = (await client.get(f"/v1/docs/{doc['id']}/versions", headers=h)).json()
    assert [v["version"] for v in versions["versions"]] == [1, 2]  # 앞 버전은 남는다


async def test_reupload_only_on_report_docs(client):
    h = await staff(client)
    pid = await project(client, h)
    other = await client.post(  # 다른 기능의 문서(다듬는 제안서)
        "/v1/refine/files",
        params={"project_id": pid},
        headers={**h, **OCTET},
        content=refine_hwpx(),
    )
    assert other.status_code == 201, other.text
    r = await again(client, h, other.json()["doc"]["doc_id"], outline_file(), base_version=1)
    assert r.status_code == 404
    # 읽은 결과도 보고서 문서에서만 본다
    r = await client.get(f"/v1/reports/{other.json()['doc']['doc_id']}/upload", headers=h)
    assert r.status_code == 404
    r = await again(client, h, "d-aaaaaaaaaaaa", outline_file(), base_version=1)
    assert r.status_code == 404
    r = await again(client, h, "../etc", outline_file(), base_version=1)
    assert r.status_code == 404


# ── 권한 ───────────────────────────────────────────────────
async def test_owner_isolation_guest_and_admin(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        ha, hb, hg = await staff(a, "E2E-0001"), await staff(b, "E2E-0002"), await guest(g)
        pid = await project(a, ha)
        mine = await upload(a, ha, pid)
        assert mine.status_code == 201
        did = mine.json()["doc"]["id"]
        # 남의 과제·남의 문서는 같은 404
        assert (await upload(b, hb, pid)).status_code == 404
        assert (await again(b, hb, did, outline_file(), base_version=1)).status_code == 404
        assert (await upload(g, hg, pid)).status_code == 404
        assert (await b.get(f"/v1/docs/{did}", headers=hb)).status_code == 404
        assert (await b.get(f"/v1/reports/{did}/upload", headers=hb)).status_code == 404
        assert (await a.get(f"/v1/reports/{did}/upload", headers=ha)).status_code == 200
        # 공용 계정도 자기 과제에는 올린다
        gpid = await project(g, hg, "공용 계정 과제")
        own = await upload(g, hg, gpid, phase="final")
        assert own.status_code == 201, own.text
        assert (await a.get(f"/v1/docs/{own.json()['doc']['id']}", headers=ha)).status_code == 404
        # 관리자는 소유자의 과제에 올리고, 문서는 소유자의 것이 된다
        admin = await upload(a, AUTH, pid, phase="final")
        assert admin.status_code == 201, admin.text
        seen = await a.get(f"/v1/docs/{admin.json()['doc']['id']}", headers=ha)
        assert seen.status_code == 200
        r = await again(a, AUTH, did, outline_file(), base_version=1)
        assert r.status_code == 200
    async with client_for(app) as anon:
        r = await anon.post("/v1/reports/files", params={"project_id": pid}, content=b"x")
        assert r.status_code == 401


async def test_missing_or_malformed_project_is_404(client):
    h = await staff(client)
    assert (await upload(client, h, "")).status_code == 404
    assert (await upload(client, h, "p-aaaaaaaaaaaa")).status_code == 404
    assert (await upload(client, h, "../../x")).status_code == 404


# ── 연구과제 홍보문과 맞물림 ───────────────────────────────
async def test_uploaded_report_counts_as_having_content_for_promo(client):
    """붙이기만 한 보고서는 '내용 없음'이고, 올려서 칸이 찬 보고서는 그 단계의 자료가 된다."""
    h = await staff(client)
    pid = await project(client, h)
    empty = await client.post(
        f"/v1/projects/{pid}/docs",
        json={
            "kind": "report",
            "form_id": "bylaw_annex06",
            "title": "붙이기만 한 보고서",
            "content": {"report_phase": "interim"},
        },
        headers=h,
    )
    assert empty.status_code == 201, empty.text
    up = (await upload(client, h, pid, phase="interim")).json()["doc"]
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    by = {r["stage"]: r for r in rows["stages"]}
    assert [s["ref"]["doc_id"] for s in by["interim"]["sources"]] == [up["id"]]
    assert [s["ref"]["doc_id"] for s in by["interim"]["empty"]] == [empty.json()["doc"]["id"]]
    # 그 빈 보고서에 파일을 올리면 자료가 된다
    r = await again(client, h, empty.json()["doc"]["id"], outline_file(), base_version=1)
    assert r.status_code == 200, r.text
    rows = (await client.get("/v1/promo/stages", params={"project_id": pid}, headers=h)).json()
    by = {r["stage"]: r for r in rows["stages"]}
    assert len(by["interim"]["sources"]) == 2 and by["interim"]["empty"] == []


# ── 올린 글은 비신뢰 ───────────────────────────────────────
async def test_uploaded_text_is_stored_as_text_only(client):
    h = await staff(client)
    pid = await project(client, h)
    nasty = '<script>alert(1)</script> & "따옴표"'
    r = await upload(client, h, pid, outline_file({**REPORT_VALUES, "goal": [nasty]}))
    assert r.status_code == 201, r.text
    doc = r.json()["doc"]
    assert doc["content"]["values"]["goal"] == [nasty]  # 글자 그대로(해석하지 않는다)
    down = await client.get(f"/v1/docs/{doc['id']}/hwpx", headers=h)
    assert down.status_code == 200
    xml = zipfile.ZipFile(io.BytesIO(down.content)).read("Contents/section0.xml").decode()
    assert "<script>" not in xml and "&lt;script&gt;" in xml


# ── 검토 반영 ──────────────────────────────────────────────
async def test_project_doc_limit_is_a_plain_refusal_not_a_500(tmp_path):
    """과제의 문서 수 상한에 닿으면 422 (공용 경로와 같은 문구) — 문서도 원본도 남지 않는다."""
    app = app_with(tmp_path, projects_yaml="enabled: true\nmax_docs_per_project: 1\n")
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        assert (await upload(c, h, pid)).status_code == 201
        r = await upload(c, h, pid)
        assert r.status_code == 422, r.text
        shared = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "content": {"report_phase": "final"},
            },
            headers=h,
        )
        assert shared.status_code == 422 and r.json()["detail"] == shared.json()["detail"]
        docs = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
        assert len(docs) == 1


async def test_child_time_limit_is_a_422_read_failure(tmp_path):
    """칸 찾기는 격리 자식의 시간 상한 아래에서 돈다 — 넘으면 '읽지 못했습니다'."""
    app = app_with(tmp_path, reports_yaml="enabled: true\nparse_timeout_sec: 0.01\n")
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        r = await upload(c, h, pid)
        assert r.status_code == 422 and "파일을 읽지 못했습니다" in r.json()["detail"]
        docs = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
        assert docs == []


async def test_without_an_original_a_filled_form_carries_a_guide_notice(tmp_path, caplog):
    """서버에 양식 원본이 없으면 인쇄된 안내 글을 거르지 못한다 — 결과에 한 줄로 알리고, 기동 때
    한 번 로그에 남긴다."""
    import logging

    from tests.fakes_reports import report_form as blank_form

    with caplog.at_level(logging.INFO, logger="rra.reports"):
        app = app_with(tmp_path)
    assert [r.getMessage() for r in caplog.records if "reports.no_original" in r.getMessage()]
    originals = tmp_path / "elsewhere"
    originals.mkdir()
    (originals / SPEC.original).write_bytes(blank_form(SPEC))
    filled = FormFillRenderer(originals).render(SPEC, REPORT_VALUES)  # 다른 곳에서 채운 양식 파일
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        r = await upload(c, h, pid, filled)
        assert r.status_code == 201, r.text
        notice = r.json()["upload"]["guide_notice"]
        assert notice == "양식 안내 글이 값에 섞였을 수 있습니다 — 확인해 주십시오"
        seen = await c.get(f"/v1/reports/{r.json()['doc']['id']}/upload", headers=h)
        assert seen.json()["upload"]["guide_notice"] == notice
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="rra.reports"):
        app_with(tmp_path / "with", original=True)
    assert not [r for r in caplog.records if "reports.no_original" in r.getMessage()]


async def test_mixed_text_is_shown_as_a_cell_to_check(tmp_path):
    """머리글을 고쳐 쓴 파일 — 값은 넣고 '확인할 칸'으로 알린다(칸 이름과 까닭)."""
    app = app_with(tmp_path, original=True)
    label = SPEC.section("utilization_record").anchor.label
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "content": {"values": REPORT_VALUES, "report_phase": "final"},
            },
            headers=h,
        )
        down = await c.get(f"/v1/docs/{made.json()['doc']['id']}/hwpx", headers=h)
        r = await upload(c, h, pid, edit_text(down.content, label, "둘째. 지어낸 다른 머리글"))
        assert r.status_code == 201, r.text
        up = r.json()["upload"]
        assert up["counts"]["check"] == 1
        assert up["check"] == [
            {
                "key": "dissemination",
                "title": "성과확산 방안",
                "reason": "다음 항목의 머리글을 찾지 못해 글이 섞였을 수 있습니다",
            }
        ]
        assert r.json()["doc"]["content"]["values"]["dissemination"]  # 값은 그대로 둔다


# ── 재검토 반영 ────────────────────────────────────────────
async def test_too_many_uploads_at_once_is_a_503_not_a_pile_up(tmp_path, monkeypatch):
    """격리 자식 동시 실행 상한 — 차례가 상한 시간 안에 오지 않으면 503 (문서는 만들지 않는다)."""
    import asyncio

    from rra.adapters.parsing import report_hwpx as adapter
    from rra.adapters.sources._sandbox import ParseRejected

    async def slow(fd, fmt, limits):
        await asyncio.sleep(0.4)
        raise ParseRejected("NotHwpx")

    monkeypatch.setattr(adapter, "run_parser", slow)
    app = app_with(tmp_path, reports_yaml="enabled: true\nmax_parallel: 1\nqueue_wait_sec: 0.05\n")
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        first, second = await asyncio.gather(upload(c, h, pid), upload(c, h, pid))
        assert sorted([first.status_code, second.status_code]) == [422, 503]
        late = first if first.status_code == 503 else second
        assert late.json()["detail"] == "지금 올리는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오."
        docs = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["documents"]
        assert docs == []


async def test_a_cell_to_check_goes_away_once_it_is_edited_and_saved(tmp_path):
    app = app_with(tmp_path, original=True)
    label = SPEC.section("utilization_record").anchor.label
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        made = await c.post(
            f"/v1/projects/{pid}/docs",
            json={
                "kind": "report",
                "form_id": "bylaw_annex06",
                "content": {"values": REPORT_VALUES, "report_phase": "final"},
            },
            headers=h,
        )
        down = await c.get(f"/v1/docs/{made.json()['doc']['id']}/hwpx", headers=h)
        r = await upload(c, h, pid, edit_text(down.content, label, "둘째. 지어낸 다른 머리글"))
        doc = r.json()["doc"]
        url = f"/v1/reports/{doc['id']}/upload"
        assert (await c.get(url, headers=h)).json()["upload"]["counts"]["check"] == 1
        values = {**doc["content"]["values"], "goal": ["다른 칸만 고쳤다."]}
        saved = await c.put(
            f"/v1/docs/{doc['id']}",
            json={"base_version": 1, "content": {**doc["content"], "values": values}},
            headers=h,
        )
        assert saved.status_code == 200
        assert (await c.get(url, headers=h)).json()["upload"]["counts"][
            "check"
        ] == 1  # 그 칸은 그대로다
        values = {**values, "dissemination": REPORT_VALUES["dissemination"]}
        saved = await c.put(
            f"/v1/docs/{doc['id']}",
            json={"base_version": 2, "content": {**doc["content"], "values": values}},
            headers=h,
        )
        assert saved.status_code == 200
        seen = (await c.get(url, headers=h)).json()["upload"]
        assert seen["check"] == [] and seen["counts"]["check"] == 0
