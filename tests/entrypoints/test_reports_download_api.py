"""보고서 [한글 파일 내려받기] REST (ADR 0120) — 공용 경로 `GET /v1/docs/{id}/hwpx`. 가짜 모드 앱.

- 응답 머리 `x-rra-form`: 양식 원본을 채운 파일(original)인가 항목 정리본(outline)인가.
- 화면에서 갓 붙인 보고서(값 칸이 없다)도 빈 양식을 받는다. 서식 없이 붙인 보고서는 409.
- 양식에서 칸을 못 찾으면 409 `form_fill_incomplete` 와 항목 제목(내부 이름 없음).
- 중간·완료를 고른 값은 서식에 칸이 없어 파일을 바꾸지 않는다.

양식은 시험 안에서 만든 가짜 별지 제6호, 자료는 모두 지어낸 것이다. 실물 원본은 있을 때만."""

from __future__ import annotations

from urllib.parse import unquote

import pytest

from rra.domain.rules import forms as form_rules
from tests.adapters.test_report_hwpx_reader import _real_originals
from tests.entrypoints.test_projects_api import client_for, staff
from tests.entrypoints.test_reports_api import SPEC, app_with, project, upload
from tests.fakes_reports import REPORT_VALUES, edit_text, report_form
from tests.form_helpers import section_xml


async def attach(c, h, pid, content, *, form_id="bylaw_annex06") -> str:
    """화면의 [보고서 붙이기]와 같은 요청."""
    body = {"kind": "report", "title": "보고서", "content": content}
    if form_id:
        body["form_id"] = form_id
    r = await c.post(f"/v1/projects/{pid}/docs", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["doc"]["id"]


@pytest.mark.parametrize("original", [False, True], ids=["outline", "original"])
async def test_the_answer_says_whether_the_original_form_was_filled(tmp_path, original):
    async with client_for(app_with(tmp_path, original=original)) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"values": REPORT_VALUES, "report_phase": "final"})
        r = await c.get(f"/v1/docs/{did}/hwpx", headers=h)
        assert r.status_code == 200, r.text
        assert r.headers["x-rra-form"] == ("original" if original else "outline")
        name = unquote(r.headers["content-disposition"].split("filename*=UTF-8''")[1])
        assert name.startswith(SPEC.name) and name.endswith(".hwpx")
        assert ("양식 원본 없음" in section_xml(r.content)) is not original
        back = await upload(c, h, pid, r.content, phase="final")
        want = form_rules.normalize(SPEC, REPORT_VALUES)
        assert back.json()["doc"]["content"]["values"] == want


@pytest.mark.parametrize("original", [False, True], ids=["outline", "original"])
async def test_a_report_just_attached_downloads_as_a_blank_form(tmp_path, original):
    async with client_for(app_with(tmp_path, original=original)) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"report_phase": "interim"})
        doc = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        assert "values" not in doc["content"]  # 화면이 만드는 꼴 — 값 칸이 없다
        r = await c.get(f"/v1/docs/{did}/hwpx", headers=h)
        assert r.status_code == 200, r.text
        if original:  # 원본 그대로 — 아무것도 지어내지 않는다
            assert section_xml(r.content) == section_xml(_stored_form(tmp_path))
        after = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        assert after["version"] == 1 and after["content"] == doc["content"]  # 읽기만 한다


def _stored_form(tmp_path) -> bytes:
    return next(tmp_path.rglob(SPEC.original)).read_bytes()


async def test_reports_attached_without_a_form_stay_refused(tmp_path):
    async with client_for(app_with(tmp_path)) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"values": REPORT_VALUES}, form_id=None)
        r = await c.get(f"/v1/docs/{did}/hwpx", headers=h)
        assert r.status_code == 409 and "서식이 없는 문서" in r.json()["detail"]


async def test_other_kinds_without_values_stay_refused(tmp_path):
    """값 칸이 없으면 빈 양식을 주는 것은 보고서뿐 — 서식이 붙은 다른 종류는 종전대로 409."""
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        ctx = app.state.api_context
        owner = next(o for o in ctx.projects.owners() if ctx.projects.list_projects(o))
        doc = ctx.projects.create_doc(
            owner,
            kind="research_plan",
            title="지어낸 계획서",
            project_id=pid,
            form_id="bylaw_annex03",
            content={},
        )
        r = await c.get(f"/v1/docs/{doc.id}/hwpx", headers=h)
        assert r.status_code == 409 and "서식이 없는 문서" in r.json()["detail"]


async def test_a_cell_missing_from_the_original_is_named_by_its_title(tmp_path):
    app = app_with(tmp_path, original=True)
    path = next(tmp_path.rglob(SPEC.original))
    path.write_bytes(edit_text(report_form(SPEC), "2. 연구목표", "지어낸 다른 머리글"))
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"values": REPORT_VALUES})
        r = await c.get(f"/v1/docs/{did}/hwpx", headers=h)
        assert r.status_code == 409 and r.json()["code"] == "form_fill_incomplete"
        assert r.json()["detail"].endswith(": 2. 연구목표") and "goal" not in r.json()["detail"]


async def test_interim_or_final_does_not_change_the_file(tmp_path):
    """서식에 중간·완료를 가르는 칸이 없다 — 인쇄된 서식 이름 그대로 나간다."""
    async with client_for(app_with(tmp_path, original=True)) as c:
        h = await staff(c)
        pid = await project(c, h)
        made = []
        for phase in ("interim", "final"):
            did = await attach(c, h, pid, {"values": REPORT_VALUES, "report_phase": phase})
            made.append((await c.get(f"/v1/docs/{did}/hwpx", headers=h)).content)
        assert section_xml(made[0]) == section_xml(made[1])


async def test_real_original_through_the_route(tmp_path):
    """실물 원본이 있으면(로컬): 내려받아 다시 올리면 모든 값이 돌아온다."""
    root = _real_originals()
    if root is None:
        pytest.skip("양식 원본(data/templates/bylaw_annex06_original.hwpx)이 없다")
    app = app_with(tmp_path, original=True)
    next(tmp_path.rglob(SPEC.original)).write_bytes((root / SPEC.original).read_bytes())
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"values": REPORT_VALUES, "report_phase": "final"})
        r = await c.get(f"/v1/docs/{did}/hwpx", headers=h)
        assert r.status_code == 200 and r.headers["x-rra-form"] == "original"
        back = (await upload(c, h, pid, r.content, phase="final")).json()["doc"]
        assert back["content"]["values"] == form_rules.normalize(SPEC, REPORT_VALUES)
