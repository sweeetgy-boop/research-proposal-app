"""보고서 화면의 "계획했던 성과"와 분야 칸 REST (ADR 0124) — 가짜 모드 앱, 자료는 지어낸 것.

고른 것만·여러 문서 합치기·기능 꺼짐·남의 과제·공용 계정·잠긴 문서, 계획 글이 보고서 값·한글 파일·
다시 올린 결과·홍보문·발표자료에 한 글자도 들어가지 않음, 분야는 확인값만·비어 있을 때만."""

from __future__ import annotations

import io
import json
import re
import zipfile

import pytest

from rra.domain.rules import forms as form_rules
from tests.entrypoints.test_outcomes_api import build, no_internal_ids
from tests.entrypoints.test_projects_api import AUTH, client_for, guest, staff
from tests.entrypoints.test_reports_api import SPEC, app_with, project, upload
from tests.entrypoints.test_reports_download_api import attach
from tests.fakes_reports import REPORT_VALUES

PATENT = "계획표식가 배수 감지 장치"
MANUAL = "계획표식나 배수 점검 매뉴얼"
MARK = "계획표식"
CONTENT = {
    "candidates": [
        {"id": "patent-1", "branch": "patent", "title": PATENT},
        {"id": "paper-1", "branch": "paper", "title": "계획표식다 고르지 않은 논문"},
    ],
    "chosen": ["patent-1"],
    "more": [{"id": "manual-1", "kind": "manual", "kind_label": "매뉴얼·지침", "title": MANUAL}],
    "more_chosen": ["manual-1"],
    "field_guess": {"field": "management", "why": "지어낸 까닭"},
}
WANT = [
    {
        "key": "intellectual_property",
        "label": "지식재산권",
        "items": [{"title": PATENT, "kind_label": "특허"}],
    },
    {
        "key": "other_outcomes",
        "label": "기타성과",
        "items": [{"title": MANUAL, "kind_label": "매뉴얼·지침"}],
    },
]


def owner_of(app, pid: str) -> str:
    return app.state.api_context.projects.find_project_owner(pid)


def add_outcomes(app, pid: str, content=CONTENT, **kwargs):
    """예상 성과(안) 문서를 저장소에 바로 둔다 — 추천(검색·AI)은 J1 의 시험이 본다."""
    return app.state.api_context.projects.create_doc(
        owner_of(app, pid),
        kind="expected_outcomes",
        title="예상 성과(안)",
        project_id=pid,
        content=content,
        **kwargs,
    )


async def planned_view(c, h, pid) -> dict:
    r = await c.get(f"/v1/reports/projects/{pid}/planned", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def planned(c, h, pid):
    return (await planned_view(c, h, pid))["groups"]


async def confirm(c, h, pid, field):
    r = await c.put(f"/v1/outcomes/projects/{pid}/field", headers=h, json={"field": field})
    assert r.status_code == 200, r.text


async def file_values(c, h, pid, did, **params) -> dict:
    """내려받은 한글 파일을 올리기의 읽기로 되짚은 값."""
    r = await c.get(f"/v1/docs/{did}/hwpx", headers=h, params=params)
    assert r.status_code == 200, r.text
    back = await upload(c, h, pid, r.content, phase="final")
    assert back.status_code == 201, back.text
    return back.json()["doc"]["content"]["values"]


def all_text(data: bytes) -> str:
    """묶음 파일(HWPX·PPTX) 안의 모든 글 — 태그를 떼어 나뉜 글자도 이어 본다."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        raw = "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
    return raw + re.sub(r"<[^>]+>", "", raw)


async def test_only_chosen_ones_of_every_document_grouped(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid, other = await project(c, h), await project(c, h, "다른 과제")
        assert await planned(c, h, pid) == []
        doc = add_outcomes(app, pid)
        assert await planned(c, h, pid) == WANT
        again = {**CONTENT, "chosen": ["patent-1", "paper-1"], "more_chosen": []}
        add_outcomes(app, pid, again)
        groups = {g["label"]: [i["title"] for i in g["items"]] for g in await planned(c, h, pid)}
        assert groups == {
            "지식재산권": [PATENT],
            "논문": ["계획표식다 고르지 않은 논문"],
            "기타성과": [MANUAL],
        }
        assert await planned(c, h, other) == []  # 다른 과제의 것은 섞이지 않는다
        no_internal_ids(groups)
        r = await c.delete(f"/v1/docs/{doc.id}", headers=h)
        assert r.status_code == 204
        assert "기타성과" not in {g["label"] for g in await planned(c, h, pid)}


async def test_unpicking_removes_the_section(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        doc = add_outcomes(app, pid)
        r = await c.put(
            f"/v1/outcomes/{doc.id}/choices", headers=h, json={"base_version": 1, "chosen": []}
        )
        assert r.status_code == 200, r.text
        assert await planned(c, h, pid) == []


async def test_only_the_owner_and_admin_can_read(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        pid = await project(a, ha)
        doc = add_outcomes(app, pid)
        url = f"/v1/reports/projects/{pid}/planned"
        ctx = app.state.api_context
        ctx.doc_access.clear()
        ctx.add_doc_access("test_access", lambda doc, who: True)  # 문서를 공유받아도
        assert (await b.get(f"/v1/outcomes/{doc.id}", headers=hb)).status_code == 200
        assert (await b.get(url, headers=hb)).status_code == 404  # 과제의 모음은 열리지 않는다
        assert (await g.get(url)).status_code == 401
        hg = await guest(g)
        assert (await g.get(url, headers=hg)).status_code == 404
        assert (await a.get("/v1/reports/projects/p-none/planned")).status_code == 404
        async with client_for(app) as admin:
            assert await planned(admin, AUTH, pid) == WANT
        # 공용 계정도 자기 과제에서는 쓴다
        mine = await project(g, hg)
        add_outcomes(app, mine)
        assert await planned(g, hg, mine) == WANT


async def test_locked_and_broken_documents_are_left_out(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        ctx = app.state.api_context
        known = ctx.known_caps
        ctx.set_known_caps(known | {"outcomes.future_rule"})
        add_outcomes(app, pid, meta={"needs": ["outcomes.future_rule"]})
        ctx.set_known_caps(known)  # 그 규칙을 모르는 코드로 되돌린 것과 같다 — 문서가 잠긴다
        # 잠긴 것은 화면이 과제 응답에서 센다
        assert await planned_view(c, h, pid) == {"groups": [], "unreadable": 0}
        broken = {**CONTENT, "candidates": [{"id": "x", "branch": "unknown", "title": "깨진 글"}]}
        add_outcomes(app, pid, broken)  # 내용의 꼴이 맞지 않는다
        assert await planned_view(c, h, pid) == {"groups": [], "unreadable": 1}
        add_outcomes(app, pid)
        assert await planned_view(c, h, pid) == {"groups": WANT, "unreadable": 1}
        lost = {**CONTENT, "more": [{"id": "manual-1"}]}  # 고른 후보의 줄만 깨졌다
        add_outcomes(app, pid, lost)
        assert await planned_view(c, h, pid) == {"groups": WANT, "unreadable": 2}


async def test_the_answer_is_cleaned(tmp_path):
    """옛 문서·손으로 고친 파일의 글도 응답에 넣기 전에 정리한다(`ctx.clean_data`)."""
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        add_outcomes(app, pid)
        seen = []
        app.state.api_context.clean_data = lambda v: seen.append(v) or {"groups": "정리됨"}
        assert await planned_view(c, h, pid) == {"groups": "정리됨"}
        assert [g["key"] for g in seen[0]["groups"]] == [g["key"] for g in WANT]


async def test_with_outcomes_off_there_is_no_plan_and_no_field(tmp_path):
    off = build(tmp_path / "off", outcomes_yaml="enabled: false\n")
    async with client_for(off) as c:
        h = await staff(c)
        pid = await project(c, h)
        add_outcomes(off, pid)
        assert await planned(c, h, pid) == []
    app = app_with(
        tmp_path / "on"
    )  # 확인해 둔 분야가 있어도 기능이 꺼지면(서비스 없음) 쓰지 않는다
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        await confirm(c, h, pid, "management")
        did = await attach(c, h, pid, {"values": {"goal": ["지어낸 목표"]}})
        assert (await file_values(c, h, pid, did))["field"] == ["management"]
        app.state.api_context.services.pop("outcomes")
        assert (await file_values(c, h, pid, did))["field"] == []


@pytest.mark.parametrize("original", [False, True], ids=["outline", "original"])
async def test_planned_titles_reach_no_value_file_promo_or_slides(tmp_path, original):
    app = app_with(tmp_path, original=original)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        add_outcomes(app, pid)
        assert await planned(c, h, pid) == WANT
        values = {k: v for k, v in REPORT_VALUES.items() if k != "field"}
        did = await attach(c, h, pid, {"values": values, "report_phase": "final"})
        doc = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        want = form_rules.normalize(SPEC, values)
        assert doc["content"]["values"] == want
        data = (await c.get(f"/v1/docs/{did}/hwpx", headers=h)).content
        assert MARK not in all_text(data)
        up = await upload(c, h, pid, data, phase="final")
        assert up.status_code == 201 and MARK not in up.text
        blank = await attach(c, h, pid, {"report_phase": "interim"})
        assert MARK not in all_text((await c.get(f"/v1/docs/{blank}/hwpx", headers=h)).content)
        r = await c.post(
            "/v1/promo/ai/draft",
            json={"stage": "final", "kinds": ["press", "news", "video"], "project_id": pid},
            headers=h,
        )
        assert r.status_code == 201, r.text
        assert MARK not in r.text
        r = await c.post(
            "/v1/slides/ai/draft", json={"project_id": pid, "kind": "final"}, headers=h
        )
        assert r.status_code == 201, r.text
        assert MARK not in r.text
        pptx = await c.get(f"/v1/slides/{r.json()['slides']['doc_id']}/pptx", headers=h)
        assert pptx.status_code == 200 and MARK not in all_text(pptx.content)
        # 저장된 어떤 보고서·홍보문·발표자료에도 없다
        ctx = app.state.api_context
        for d in ctx.projects.list_docs(owner_of(app, pid), project_id=pid):
            if d.kind != "expected_outcomes":
                assert MARK not in json.dumps([d.content, d.meta], ensure_ascii=False), d.kind


@pytest.mark.parametrize("original", [False, True], ids=["outline", "original"])
async def test_an_empty_field_goes_out_as_the_confirmed_one(tmp_path, original):
    app = app_with(tmp_path, original=original)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        add_outcomes(app, pid)  # 앱의 짐작(경영)이 들어 있다
        did = await attach(c, h, pid, {"values": {"goal": ["지어낸 목표"]}})
        assert (await file_values(c, h, pid, did))["field"] == []  # 짐작은 쓰지 않는다
        await confirm(c, h, pid, "technology")
        assert (await file_values(c, h, pid, did))["field"] == ["technology"]
        doc = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        assert doc["version"] == 1 and doc["content"]["values"]["field"] == []  # 저장하지 않는다
        assert (await file_values(c, h, pid, did, version=1))[
            "field"
        ] == []  # 옛 버전은 저장된 그대로
        # 값 칸이 없는 갓 붙인 보고서도 — 분야 칸만 채워진 빈 양식
        fresh = await attach(c, h, pid, {"report_phase": "final"})
        filled = all_text((await c.get(f"/v1/docs/{fresh}/hwpx", headers=h)).content)
        await confirm(c, h, pid, None)
        assert filled != all_text((await c.get(f"/v1/docs/{fresh}/hwpx", headers=h)).content)
        assert (await file_values(c, h, pid, did))["field"] == []


async def test_a_picked_field_wins_and_does_not_change_the_project(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        await confirm(c, h, pid, "technology")
        did = await attach(c, h, pid, {"values": {"field": ["management"], "goal": ["목표"]}})
        assert (await file_values(c, h, pid, did))["field"] == ["management"]
        r = await c.put(
            f"/v1/docs/{did}",
            headers=h,
            json={"base_version": 1, "content": {"values": {"field": [], "goal": ["고침"]}}},
        )
        # 저장할 때 서버가 몰래 채우지 않는다
        assert r.status_code == 200 and r.json()["doc"]["content"]["values"]["field"] == []
        got = (await c.get(f"/v1/projects/{pid}", headers=h)).json()["project"]["outcomes"]
        assert got["field"] == "technology"


async def test_shared_readers_get_the_stored_file_and_admin_the_owners(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as a, client_for(app) as b, client_for(app) as admin:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        pid, theirs = await project(a, ha), await project(b, hb)
        await confirm(a, ha, pid, "technology")
        await confirm(b, hb, theirs, "management")
        did = await attach(a, ha, pid, {"values": {"goal": ["지어낸 목표"]}})
        assert (await b.get(f"/v1/docs/{did}/hwpx", headers=hb)).status_code == 404
        ctx = app.state.api_context
        ctx.doc_access.clear()
        ctx.add_doc_access("test_access", lambda doc, who: True)
        r = await b.get(f"/v1/docs/{did}/hwpx", headers=hb)
        assert r.status_code == 200
        back = await upload(b, hb, theirs, r.content, phase="final")
        assert back.json()["doc"]["content"]["values"]["field"] == []
        r = await admin.get(f"/v1/docs/{did}/hwpx", headers=AUTH)
        back = await upload(b, hb, theirs, r.content, phase="final")
        assert back.json()["doc"]["content"]["values"]["field"] == ["technology"]


async def test_other_forms_with_a_field_cell(tmp_path):
    """별지 제7호(중단 연구과제 보고서)로 붙인 보고서도 같은 자리에서 채운다."""
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        did = await attach(c, h, pid, {"values": {}}, form_id="bylaw_annex07")
        before = all_text((await c.get(f"/v1/docs/{did}/hwpx", headers=h)).content)
        await confirm(c, h, pid, "technology")
        after = all_text((await c.get(f"/v1/docs/{did}/hwpx", headers=h)).content)
        assert before != after


async def test_an_unreadable_field_store_does_not_block_the_download(tmp_path):
    app = app_with(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        pid = await project(c, h)
        await confirm(c, h, pid, "technology")
        did = await attach(c, h, pid, {"values": {"goal": ["지어낸 목표"]}})

        def broken(*_a, **_k):
            raise OSError("디스크 오류")

        app.state.api_context.services["outcomes"].fields.store.get = broken
        assert (await file_values(c, h, pid, did))["field"] == []
