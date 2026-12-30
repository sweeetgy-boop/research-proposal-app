"""보면서 고치는 편집 화면 REST (ADR 0132, 계약 docs/contracts/editor.md) — 가짜 모드 앱.

스위치·권한·자동 저장·버전·충돌·잠김·기존 화면과의 어울림·한글 파일의 글. 자료는 모두 지어낸
것이다.
"""

from __future__ import annotations

import html
import json
import re

import pytest

from rra.adapters.rendering.hwpx_format import Header
from rra.domain.rules import guest_cap
from tests.entrypoints import test_rollback_safety as rollback
from tests.entrypoints.editor_helpers import (
    PLAN_VALUES,
    body,
    cell,
    drafted,
    editor_app,
    editor_settings,
    opened,
    para,
    switch,
    texts,
)
from tests.entrypoints.test_projects_api import AUTH, client_for, guest, new_run, staff
from tests.entrypoints.test_shared_view_api import (
    leaks,
    people,  # noqa: F401 — 픽스처
    share,
)
from tests.form_helpers import body_paragraphs, tables

ROUTES = {
    ("GET", "/v1/editor/{ref}"),
    ("PUT", "/v1/editor/{ref}/working"),
    ("DELETE", "/v1/editor/{ref}/working"),
    ("POST", "/v1/editor/{ref}/versions"),
    ("POST", "/v1/editor/{ref}/restore"),
    # 고른 문단을 AI 로 고치기 (ADR 0134) — 시험은 test_editor_rewrite_api.py
    ("GET", "/v1/editor/ai/actions"),
    ("POST", "/v1/editor/{ref}/ai/rewrite"),
}


@pytest.fixture
def app(tmp_path):
    return editor_app(tmp_path)


@pytest.fixture
async def c(app):
    async with client_for(app) as made:
        yield made


async def make_plan(c, h, values=PLAN_VALUES, *, content=None) -> str:
    """연구계획서 하나 — 만들기는 이어 쓰기 경로로만 되므로 관리자 객체로 만든다."""
    app = c._transport.app
    ctx = app.state.api_context
    r = await c.post("/v1/projects", headers=h, json={"title": "지어낸 과제"})
    pid = r.json()["project"]["id"]
    owner = ctx.projects.find_project_owner(pid)
    doc = ctx.projects.create_doc(
        owner,
        kind="research_plan",
        title="지어낸 계획서",
        project_id=pid,
        form_id="bylaw_annex03",
        content={"values": values, **(content or {})},
        meta={"proposal": {"version": 1}},
    )
    return doc.id


async def put(c, h, ref, data):
    return await c.put(f"/v1/editor/{ref}/working", headers=h, json=data)


async def post(c, h, ref, data):
    return await c.post(f"/v1/editor/{ref}/versions", headers=h, json=data)


async def draft(c, h, rid) -> dict:
    return (await c.get(f"/v1/runs/{rid}/draft", headers=h)).json()


def section(d: dict, key: str) -> list[dict]:
    return next(s for s in d["sections"] if s["key"] == key)["sentences"]


# ── 스위치 ────────────────────────────────────────────────
async def test_off_is_the_same_as_before(tmp_path):
    """스위치를 끄면 — 주소가 없고, 응답 규격·기능 표의 다른 부분이 켠 것과 같다."""
    off = editor_app(tmp_path / "off", on=False)
    on = editor_app(tmp_path / "on")
    async with client_for(off) as c:
        assert (await c.get("/healthz")).json()["features"]["editor"] is False
        assert (await c.get("/v1/editor/20260101000000-aaaaaaaa", headers=AUTH)).status_code == 404
    a, b = off.openapi(), on.openapi()
    extra = {p for p in b["paths"] if p not in a["paths"]}
    assert extra == {p for _, p in ROUTES}
    assert all(b["paths"][p] == a["paths"][p] for p in a["paths"])
    same = a["components"]["schemas"]
    assert all(b["components"]["schemas"][k] == v for k, v in same.items())  # 이름이 겹치지 않는다


def test_routes_are_plain_calls(app):
    found = {
        (m, r.path)
        for r in app.routes
        if r.path.startswith("/v1/editor")
        for m in (r.methods or ()) - {"HEAD"}
    }
    assert found == ROUTES
    for method, path in ROUTES:
        if method == "POST":
            real = path.replace("{ref}", "20260101000000-aaaaaaaa")
            ai = "/ai/" in path
            assert guest_cap.is_ai_call("POST", real) is ai
            assert guest_cap.is_plain_post(real) is not ai


def test_unknown_document_kind_in_the_settings_is_refused(tmp_path):
    from rra.composition import build_api

    settings = editor_settings(tmp_path)
    path = settings.config_dir / "editor.yaml"
    path.write_text(path.read_text("utf-8").replace("research_plan:", "reserch_plan:"), "utf-8")
    with pytest.raises(ValueError, match="reserch_plan"):
        build_api(settings)


# ── 제안서 ────────────────────────────────────────────────
async def test_proposal_open_edit_save(c):
    h = await staff(c)
    rid = await drafted(c, h)
    before = await draft(c, h, rid)
    doc = await opened(c, h, rid)
    assert doc["kind"] == "proposal" and doc["editable"] and doc["working"] is None
    states = {x["key"]: x["state"] for x in doc["cells"]}
    assert states["objective"] == "editable" and states["title"] == "editable"
    assert states["task_type"] == "fixed" and states["budget_amount"] == "fixed"
    assert states["proposer_name"] == "signature" and states["seal"] == "signature"
    assert all(x["reason"] for x in doc["cells"] if x["state"] != "editable")
    for s in before["sections"]:
        if s["key"] in states and states[s["key"]] == "editable":
            assert texts(cell(doc, s["key"])) == [x["text"] for x in s["sentences"]]
    assert any(b["kind"] == "figure" for x in doc["cells"] for b in x["blocks"])

    first = cell(doc, "objective")["blocks"][0]
    old = section(before, "objective")[0]
    blocks = [para("고쳐 쓴 목적이다.", first["id"]), *cell(doc, "objective")["blocks"][1:]]
    r = await put(c, h, rid, body(doc, {"objective": blocks}, screen="a", seq=1))
    assert r.status_code == 200, r.text
    assert (r.json()["version"], r.json()["saved"]) == (doc["version"], True)
    # 기존 화면도 저장하지 않은 편집이 있는 것을 안다 → ⑤ 로 넘어가지 않는다
    state = (await c.get(f"/v1/runs/{rid}", headers=h)).json()
    assert state["flow"]["has_working"] is True

    doc = await opened(c, h, rid)
    assert doc["working"]["cells"] == ["objective"] and doc["rev"] == r.json()["rev"]
    r = await post(c, h, rid, body(doc, note="다듬음"))
    assert r.status_code == 200 and r.json()["version"] == doc["version"] + 1
    after = await draft(c, h, rid)
    new = section(after, "objective")[0]
    assert new["text"] == "고쳐 쓴 목적이다."
    assert new["evidence"] == old["evidence"] and new["origin"] == "proposer_edit"
    for s in before["sections"]:
        if s["key"] != "objective":
            mine = section(after, s["key"])
            assert [(x["text"], x["evidence"], x["origin"], x["bold"]) for x in mine] == [
                (x["text"], x["evidence"], x["origin"], x["bold"]) for x in s["sentences"]
            ]
    state = (await c.get(f"/v1/runs/{rid}", headers=h)).json()
    assert state["flow"]["has_working"] is False


async def test_cells_carry_the_bullet_the_file_puts_in_front(c):
    """머리표는 글이 아니라 칸의 값으로 온다 — 화면이 문서 종류를 보고 짐작하지 않는다."""
    doc = await opened(c, AUTH, await drafted(c, AUTH))
    assert {x["bullet"] for x in doc["cells"] if x["shape"] == "lines"} == {"○"}
    assert {x["bullet"] for x in doc["cells"] if x["shape"] != "lines"} == {""}
    assert not any(t.startswith("○") for x in doc["cells"] for t in texts(x))


async def test_untouched_sections_are_stored_byte_for_byte(app, c):
    h = await staff(c)
    rid = await drafted(c, h)
    runs = app.state.api_context.runs
    owner = runs.find_owner(rid)
    doc = await opened(c, h, rid)
    before = await runs.get_version(owner, rid, doc["version"])
    everything = {
        x["key"]: x["blocks"] for x in doc["cells"] if x["state"] == "editable"
    }  # 화면이 모든 칸을 통째로 보내도 바뀐 칸만 바뀐다
    everything["method"] = [*everything["method"], para("덧붙인 문단이다.")]
    r = await post(c, h, rid, body(doc, everything))
    after = await runs.get_version(owner, rid, r.json()["version"])
    for a, b in zip(before.sections, after.sections, strict=True):
        if a.key == "method":
            assert [s.model_dump_json() for s in b.sentences[:-1]] == [
                s.model_dump_json() for s in a.sentences
            ]
        else:
            assert a.model_dump_json() == b.model_dump_json()
    assert before.figures == after.figures and before.photos == after.photos


async def test_bold_only_edit_is_kept_and_blocks_review(c):
    """글은 같고 굵게만 바뀐 편집 — ④ 임시 저장은 '바뀐 것 없음'으로 본다."""
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    r = await post(
        c, h, rid, body(doc, {"method": [para("이 문단에 지어낸 표현 하나를 적어 둔다.")]})
    )
    doc = await opened(c, h, rid)
    runs = [
        {"text": "이 문단에 "},
        {"text": "지어낸 표현", "bold": True},
        {"text": " 하나를 적어 둔다."},
    ]
    only = {"kind": "paragraph", "id": cell(doc, "method")["blocks"][0]["id"], "runs": runs}
    r = await put(c, h, rid, body(doc, {"method": [only]}))
    assert r.status_code == 200 and r.json()["notices"] == [], r.text
    state = (await c.get(f"/v1/runs/{rid}", headers=h)).json()
    assert state["flow"]["has_working"] is True
    seen = await opened(c, h, rid)
    assert cell(seen, "method")["blocks"][0]["runs"][1] == runs[1]
    r = await post(c, h, rid, body(seen))
    assert r.json()["saved"] is True
    assert section(await draft(c, h, rid), "method")[0]["bold"] == ["지어낸 표현"]


async def test_photos_follow_their_paragraph(app, c):
    from rra.domain.models.photo import Photo, PhotoGroup

    h = await staff(c)
    rid = await drafted(c, h)
    runs = app.state.api_context.runs
    owner = runs.find_owner(rid)
    now = await runs.get_version(owner, rid, (await opened(c, h, rid))["version"])
    group = PhotoGroup(
        id="pgaaaa01",
        section="tech_importance",
        after=1,
        caption="지어낸 현장",
        photos=[Photo(id="0" * 32, width=800, height=600)],
    )
    runs.store.save_version(owner, rid, now.model_copy(update={"photos": [group]}))
    doc = await opened(c, h, rid)
    blocks = cell(doc, "tech_importance")["blocks"]
    kinds = [b["kind"] if b["kind"] == "paragraph" else b["source"] for b in blocks]
    assert kinds[:2] == ["paragraph", "photo"] and kinds[-1] == "figure"
    first = blocks[0]
    moved = [para("맨 앞에 넣은 문단이다."), *blocks]
    r = await put(c, h, rid, body(doc, {"tech_importance": moved}))
    assert r.status_code == 200, r.text
    shown = cell(await opened(c, h, rid), "tech_importance")["blocks"]
    r = await post(c, h, rid, body(await opened(c, h, rid)))
    after = cell(await opened(c, h, rid), "tech_importance")["blocks"]
    for seen in (shown, after):  # 저장 전에 보인 자리 = 저장한 뒤의 자리
        at = next(i for i, b in enumerate(seen) if b.get("source") == "photo")
        assert at == 2 and seen[1]["runs"] == first["runs"]


async def test_old_screen_and_new_screen_share_one_working_copy(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    await put(c, h, rid, body(doc, {"objective": [para("새 화면에서 쓴 글이다.")]}))
    working = (await c.get(f"/v1/runs/{rid}/draft/working", headers=h)).json()["working"]
    assert working["sections"][0]["texts"] == ["새 화면에서 쓴 글이다."]
    seen = await opened(c, h, rid)

    old = {
        "base_version": doc["version"],
        "sections": [{"section": "method", "texts": ["옛 화면에서 쓴 글이다."]}],
    }
    r = await c.put(f"/v1/runs/{rid}/draft/working", headers=h, json=old)
    assert r.status_code == 200, r.text
    now = await opened(c, h, rid)
    assert now["rev"] > seen["rev"] and now["working"]["cells"] == ["method"]
    assert texts(cell(now, "method")) == ["옛 화면에서 쓴 글이다."]
    r = await put(c, h, rid, body(seen, {"objective": [para("모르고 쓴 글이다.")]}))
    assert r.status_code == 409 and r.json()["conflict"]["kind"] == "working"

    assert (await c.delete(f"/v1/runs/{rid}/draft/working", headers=h)).status_code == 204
    gone = await opened(c, h, rid)
    assert gone["working"] is None
    # ④ 가 제 글을 버린 것은 버린 것이고, 여기서 쓴 글은 ④ 가 지우지 못한다
    assert [x["text"] for e in gone["leftover"] for x in e["cells"]] == ["새 화면에서 쓴 글이다."]


@pytest.mark.parametrize("figure_button", [False, True])
async def test_old_screen_text_from_an_older_version_is_left_over_not_laid_on_top(c, figure_button):
    """④ 창이 옛 버전을 고쳐 둔 임시 저장(통문 전체) — 그 사이 저장된 다른 글을 덮지 않는다
    (ADR 0143). 그 뒤 그림 단추로 글이 같은 새 버전이 생겨도 같다."""
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    whole = {
        s["key"]: [x["text"] for x in s["sentences"]] for s in (await draft(c, h, rid))["sections"]
    }
    r = await post(c, h, rid, body(doc, {"objective": [para("먼저 저장한 목적이다.")]}))
    assert r.status_code == 200, r.text
    mine = await opened(c, h, rid)
    await put(c, h, rid, body(mine, {"title": [para("여기서 쓰던 제목")]}))
    late = {**whole, "method": ["옛 버전에서 고친 방법이다."]}
    r = await c.put(
        f"/v1/runs/{rid}/draft/working",
        headers=h,
        json={
            "base_version": doc["version"],
            "sections": [{"section": k, "texts": v} for k, v in late.items()],
        },
    )
    assert r.status_code == 200, r.text
    if figure_button:
        latest = await draft(c, h, rid)
        r = await c.post(
            f"/v1/runs/{rid}/figures/{latest['figures'][0]['id']}",
            headers=h,
            json={"action": "regenerate", "base_version": latest["version"]},
        )
        assert r.status_code == 200, r.text
        assert (await draft(c, h, rid))["version"] == latest["version"] + 1
    now = await opened(c, h, rid)
    assert texts(cell(now, "objective")) == ["먼저 저장한 목적이다."]
    assert now["working"]["cells"] == ["title"]
    (entry,) = now["leftover"]
    assert entry["base_version"] == doc["version"] and entry["saved_at"]
    assert [x["text"] for x in entry["cells"]] == ["옛 버전에서 고친 방법이다."]
    again = await opened(c, h, rid)  # 한 번만 옮긴다 — 열 때마다 번호가 바뀌지 않는다
    assert (again["rev"], again["leftover"]) == (now["rev"], now["leftover"])
    kept = (await c.get(f"/v1/runs/{rid}/draft/working", headers=h)).json()["working"]
    assert [x["section"] for x in kept["sections"]] == ["title"]


async def test_conflicts_carry_what_the_screen_needs(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    a = body(doc, {"objective": [para("첫 화면의 글이다.")]}, screen="a", seq=1)
    b = body(doc, {"objective": [para("둘째 화면의 글이다.")]}, screen="b", seq=1)
    assert (await put(c, h, rid, a)).status_code == 200
    r = await put(c, h, rid, b)
    assert r.status_code == 409 and r.headers["content-type"].startswith("application/problem+json")
    problem = r.json()
    assert problem["code"] == "edit_conflict"
    assert problem["detail"] == "다른 화면에서 고쳤습니다. 내 글은 지우지 않았습니다."
    title = cell(doc, "objective")["title"]
    assert problem["conflict"]["kind"] == "working"
    assert problem["conflict"]["cells"] == [{"key": "objective", "title": title}]

    saved = await post(c, h, rid, {**a, "seq": 2, "base_rev": 1})
    assert saved.status_code == 200, saved.text
    r = await post(c, h, rid, b)
    assert r.status_code == 409
    conflict = r.json()["conflict"]
    assert (conflict["kind"], conflict["by"]) == ("version", "person")
    assert conflict["version"] == doc["version"] + 1 and conflict["saved_at"]


async def test_figures_arriving_while_editing_do_not_conflict(app, c):
    """그림이 붙어 버전만 오른 것은 충돌이 아니다 — 쓰던 글이 새 버전 위로 옮겨 간다."""
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    first = cell(doc, "objective")["blocks"][0]["id"]
    one = await put(c, h, rid, body(doc, {"objective": [para("쓰던 글이다.", first)]}))
    figure = (await draft(c, h, rid))["figures"][0]
    r = await c.post(
        f"/v1/runs/{rid}/figures/{figure['id']}",
        headers=h,
        json={"action": "regenerate", "base_version": doc["version"]},
    )
    assert r.status_code == 200, r.text  # 새 버전 — 글은 그대로
    late = {
        **body(doc, {"objective": [para("더 쓴 글이다.", first)]}),
        "base_rev": one.json()["rev"],
    }
    r = await put(c, h, rid, late)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["rebased"] is True and got["version"] == doc["version"] + 1
    assert got["id_map"][first] == first.replace(f"s{doc['version']}:", f"s{got['version']}:")
    r = await post(c, h, rid, body(await opened(c, h, rid)))
    new = section(await draft(c, h, rid), "objective")[0]
    assert new["text"] == "더 쓴 글이다." and new["origin"] == "proposer_edit"


async def test_drawing_figures_and_ai_work(app, c, monkeypatch):
    h = await staff(c)
    rid = await drafted(c, h)
    runs = app.state.api_context.runs
    real = runs.status
    now = {}

    async def status(user, run_id):
        return (await real(user, run_id)).model_copy(update=now)

    monkeypatch.setattr(runs, "status", status)
    now["figures_status"] = "drawing"
    doc = await opened(c, h, rid)
    assert doc["editable"] and [n["code"] for n in doc["notices"]] == ["figures_drawing"]
    for value, words in (("final_reviewing", "검토 중"), ("running", "작성하고 있습니다")):
        now["status"] = value
        doc = await opened(c, h, rid)
        assert not doc["editable"] and words in doc["reason"]
        assert "final_reviewing" not in json.dumps(doc)
        r = await put(c, h, rid, body(doc, {"objective": [para("글")]}))
        assert r.status_code == 409 and r.json()["code"] == "edit_locked"
        assert (await post(c, h, rid, body(doc))).status_code == 409
        r = await c.post(
            f"/v1/editor/{rid}/restore",
            headers=h,
            json={"version": 1, "base_version": doc["version"], "base_rev": doc["rev"]},
        )
        assert r.status_code == 409 and r.json()["code"] == "edit_locked"


async def test_while_the_draft_is_being_written(c):
    h = await staff(c)
    r = await c.post(
        "/v1/runs",
        headers=h,
        json={
            "goal": "배수 개선",
            "title_hint": "지어낸 연구",
            "current_state": "배수 불량",
            "root_cause": "막힘",
            "limitation": "주기가 길다",
            "acknowledged": True,
        },
    )
    rid = r.json()["run_id"]
    doc = await opened(c, h, rid)  # 아직 초안이 없어도 열리고, 고칠 수는 없다
    if doc["version"] == 0:
        assert not doc["editable"] and doc["reason"]
        r = await put(c, h, rid, body(doc, {"objective": [para("글")]}))
        assert r.status_code in (409, 422)


async def test_restore_and_old_version(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    r = await post(c, h, rid, body(doc, {"objective": [para("고친 목적이다.")]}))
    v2 = r.json()
    old = await opened(c, h, rid, version=doc["version"])
    assert not old["editable"] and old["version"] == doc["version"]
    assert texts(cell(old, "objective")) == texts(cell(doc, "objective"))
    r = await c.post(
        f"/v1/editor/{rid}/restore",
        headers=h,
        json={"version": doc["version"], "base_version": v2["version"], "base_rev": v2["rev"]},
    )
    assert r.status_code == 200 and r.json()["version"] == v2["version"] + 1, r.text
    now = await opened(c, h, rid)
    assert texts(cell(now, "objective")) == texts(cell(doc, "objective"))
    assert now["rev"] == r.json()["rev"]
    assert (await c.get(f"/v1/editor/{rid}?version=99", headers=h)).status_code == 404


async def test_rejections_say_which_cell(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    r = await put(c, h, rid, body(doc, {"budget_amount": [para("1억 원")]}))
    assert r.status_code == 422 and r.json()["code"] == "cell_not_editable"
    assert cell(doc, "budget_amount")["title"] in r.json()["detail"]
    r = await put(c, h, rid, body(doc, {"objective": [para("가" * 4001)]}))
    assert r.status_code == 422 and r.json()["code"] == "edit_rejected"
    r = await put(c, h, rid, body(doc, {"nope": []}))
    assert r.status_code == 422
    r = await put(c, h, rid, {**body(doc), "html": "<b>"})
    assert r.status_code == 422
    assert (await opened(c, h, rid))["working"] is None  # 거절은 아무것도 남기지 않는다
    r = await put(c, h, rid, body(doc, {"objective": [para("앞\x07뒤 글이다.")]}))
    assert r.status_code == 200
    assert texts(cell(await opened(c, h, rid), "objective")) == ["앞뒤 글이다."]


# ── 연구계획서 ─────────────────────────────────────────────
async def test_plan_cells_and_save(c):
    h = await staff(c)
    ref = await make_plan(c, h)
    doc = await opened(c, h, ref)
    states = {x["key"]: x["state"] for x in doc["cells"]}
    assert states["final_goal"] == states["yearly_goals"] == states["staff"] == "editable"
    assert states["budget_total"] == states["cost_labor_internal"] == "computed"
    assert states["seal"] == states["submitter_name"] == "signature"
    staff_table = cell(doc, "staff")["blocks"][0]  # 성명 칸은 보이고 고칠 수 있다
    assert staff_table["rows"][0]["cells"]["name"] == "가나다"

    goals = cell(doc, "yearly_goals")["blocks"][0]
    goals["rows"].append({"cells": {"year": "2차년도", "goal": "현장에서 시험한다"}})
    r = await put(c, h, ref, body(doc, {"yearly_goals": [goals]}))
    assert r.status_code == 200, r.text
    assert (await c.get(f"/v1/docs/{ref}", headers=h)).json()["doc"]["version"] == 1
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {"final_goal": [para("고친 목표다.")]}))
    assert r.status_code == 200 and r.json()["version"] == 2, r.text
    values = (await c.get(f"/v1/docs/{ref}", headers=h)).json()["doc"]["content"]["values"]
    assert values["final_goal"] == ["고친 목표다."]
    assert [x["year"] for x in values["yearly_goals"]] == ["1차년도", "2차년도"]
    assert values["effect_other"] == PLAN_VALUES["effect_other"]

    r = await c.post(
        f"/v1/editor/{ref}/restore",
        headers=h,
        json={"version": 1, "base_version": 2, "base_rev": r.json()["rev"]},
    )
    assert r.json()["version"] == 3
    values = (await c.get(f"/v1/docs/{ref}", headers=h)).json()["doc"]["content"]["values"]
    assert values["final_goal"] == PLAN_VALUES["final_goal"]


async def test_plan_verdicts_are_what_the_save_rule_really_does(app, c):
    """칸 판정표가 저장 규칙과 어긋나지 않는다 — 모든 칸에 글을 넣어 저장 규칙에 직접 물어본다.
    고칠 수 있다고 한 칸은 규칙을 지나 그대로 남고, 못 고친다고 한 칸은 규칙이 되돌린다."""
    h = await staff(c)
    ref = await make_plan(c, h)
    ctx = app.state.api_context
    now = ctx.projects.get_doc(ctx.projects.find_doc_owner(ref), ref)
    spec = ctx.forms["bylaw_annex03"]
    doc = await opened(c, h, ref)
    for s in spec.sections:
        probe = {
            "text": "넣어 본 글",
            "paragraphs": ["넣어 본 글"],
            "table": [{s.columns[0].key: "넣어 본 글"}] if s.columns else [],
            "choice": [s.options[-1].key] if s.options else [],
            "blank": "넣어 본 글",
        }[s.kind]
        content = {**now.content, "values": {**now.content["values"], s.key: probe}}
        out = ctx.guard_content("research_plan", now, content, None)["values"].get(s.key)
        kept = "넣어 본 글" in str(out) or (s.kind == "choice" and out == probe)
        assert kept is (cell(doc, s.key)["state"] == "editable"), s.key


async def test_plan_save_rule_cannot_be_bypassed(app, c):
    """저장 규칙이 거절하면 저장되지 않고 화면 문구가 나온다."""
    from rra.domain.rules.project_docs import GuardRejected

    h = await staff(c)
    ref = await make_plan(c, h)
    ctx = app.state.api_context
    name, _ = ctx.doc_guards["research_plan"]

    def refuse(doc, content, who):
        raise GuardRejected("지어낸 거절 까닭입니다.")

    ctx.doc_guards["research_plan"] = (name, refuse)
    doc = await opened(c, h, ref)
    r = await post(c, h, ref, body(doc, {"final_goal": [para("고친 목표다.")]}))
    assert r.status_code == 422 and r.json()["code"] == "edit_rejected"
    assert r.json()["detail"] == "지어낸 거절 까닭입니다."
    assert (await opened(c, h, ref))["version"] == 1


async def test_plan_changed_by_the_plan_screen_is_a_conflict(c):
    h = await staff(c)
    ref = await make_plan(c, h)
    doc = await opened(c, h, ref)
    values = {**PLAN_VALUES, "final_goal": ["다른 화면에서 고친 목표다."]}
    r = await c.put(
        f"/v1/docs/{ref}", headers=h, json={"base_version": 1, "content": {"values": values}}
    )
    assert r.status_code == 200, r.text
    r = await post(c, h, ref, body(doc, {"effect_other": [para("내 글이다.")]}))
    assert r.status_code == 409
    title = cell(doc, "final_goal")["title"]
    assert r.json()["conflict"]["cells"] == [{"key": "final_goal", "title": title}]


async def test_value_the_form_cannot_read_is_shown_locked_not_erased(c):
    h = await staff(c)
    ref = await make_plan(c, h, {**PLAN_VALUES, "effect_technical": {"옛": "모양"}})
    doc = await opened(c, h, ref)
    assert cell(doc, "effect_technical")["state"] == "fixed"
    assert cell(doc, "effect_technical")["reason"]


# ── 권한 ─────────────────────────────────────────────────
async def test_only_the_owner(app, c):
    h = await staff(c)
    rid, ref = await new_run(c, h), await make_plan(c, h)
    calls = [
        ("GET", "", None),
        ("PUT", "/working", {"base_version": 1, "base_rev": 0}),
        ("DELETE", "/working?base_version=1&base_rev=0", None),
        ("POST", "/versions", {"base_version": 1, "base_rev": 0}),
        ("POST", "/restore", {"version": 1, "base_version": 1, "base_rev": 0}),
    ]
    async with client_for(app) as other, client_for(app) as visitor, client_for(app) as nobody:
        ho, hv = await staff(other, "E2E-0002"), await guest(visitor)
        for thing in (rid, ref):
            for method, tail, data in calls:
                url = f"/v1/editor/{thing}{tail}"
                for who, head in ((other, ho), (visitor, hv)):
                    r = await who.request(method, url, headers=head, json=data)
                    assert r.status_code == 404, (method, url, r.text)
                assert (await nobody.request(method, url, json=data)).status_code == 401
    r = await c.put(f"/v1/editor/{rid}/working", json={"base_version": 1, "base_rev": 0})
    assert r.status_code == 403  # CSRF
    for bad in ("..%2f..%2fetc", "nope", "d-zzzz"):
        assert (await c.get(f"/v1/editor/{bad}", headers=h)).status_code == 404


async def test_admin_reads_and_writes_exactly_as_on_the_existing_paths(app, c):
    """관리자는 지금 기존 경로에서 되는 만큼이다 — 편집 화면이 더 열어 주지 않는다."""
    h = await staff(c)
    rid, ref = await new_run(c, h), await make_plan(c, h)
    async with client_for(app) as admin:
        for old, new in ((f"/v1/runs/{rid}/draft", rid), (f"/v1/docs/{ref}", ref)):
            a = (await admin.get(old, headers=AUTH)).status_code
            b = (await admin.get(f"/v1/editor/{new}", headers=AUTH)).status_code
            assert a == b, old
        r = await admin.put(
            f"/v1/docs/{ref}", headers=AUTH, json={"base_version": 99, "title": "지어낸"}
        )
        s = await admin.put(
            f"/v1/editor/{ref}/working", headers=AUTH, json={"base_version": 99, "base_rev": 9}
        )
        assert (r.status_code == 404) is (s.status_code == 404)


async def test_shared_reader_gets_nothing_from_the_editor(people):  # noqa: F811
    m, ids, secrets = await share(people, "research_plan")
    from tests.entrypoints.shared_crawl import crawl

    replies = await crawl(people.app, people.b, people.hb, ids)
    mine = [r for r in replies if r.path.startswith("/v1/editor/{ref}")]
    assert mine and {r.status for r in mine} <= {404, 422}
    assert leaks(replies, m, secrets) == []


async def test_shared_proposal_does_not_open_the_editor(tmp_path):
    """제안서 공유(ADR 0128)를 켜고 의견 쓰기로 공유해도 편집 화면은 주인만 연다."""
    from rra.composition import build_api

    settings = editor_settings(tmp_path)
    path = settings.config_dir / "shares.yaml"
    path.write_text(re.sub(r"(proposals:\n  enabled: )false", r"\1true", path.read_text("utf-8")))
    app = build_api(settings, sse_poll_sec=0.01)
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a), await staff(b, "E2E-0002")
        rid = await drafted(a, ha)
        give = {"doc_id": rid, "staff_no": "E2E-0002", "level": "comment"}
        r = await a.post("/v1/shares", headers=ha, json=give)
        assert r.status_code == 201, r.text
        for url in (f"/v1/editor/{rid}", f"/v1/editor/{rid}?version=1"):
            assert (await b.get(url, headers=hb)).status_code == 404
        doc = await opened(a, ha, rid)
        edit = body(doc, {"objective": [para("남이 쓴 글이다.")]})
        assert (await put(b, hb, rid, edit)).status_code == 404
        assert (await post(b, hb, rid, edit)).status_code == 404
        assert (await opened(a, ha, rid)) == doc


async def test_locked_document(tmp_path):
    """모르는 규칙이 걸린 문서(ADR 0108)는 편집 화면으로도 열리지 않는다."""
    app = editor_app(tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        ref = await make_plan(c, h)
        ctx = app.state.api_context
        owner = ctx.projects.find_doc_owner(ref)
        doc = ctx.projects.get_doc(owner, ref)
        meta = {**doc.meta, "needs": ["plans.unknown"]}
        ctx.projects.store.save_doc(doc.model_copy(update={"meta": meta}))
        r = await c.get(f"/v1/editor/{ref}", headers=h)
        assert r.status_code == 409 and r.json()["code"] == "doc_locked"
        r = await put(c, h, ref, {"base_version": 1, "base_rev": 0})
        assert r.status_code == 409 and r.json()["code"] == "doc_locked"


# ── 파일 저장소 · 되돌리기 ───────────────────────────────────
async def test_on_disk_only_a_new_file_appears_and_the_old_code_reads_on(tmp_path):
    """자동 저장은 새 파일 하나만 더하고, 편집 화면을 모르는(꺼진) 앱은 저장된 버전과 ④ 의 임시
    저장을 그대로 읽는다."""
    settings = editor_settings(tmp_path)
    app = rollback._build(settings, tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        rid = await drafted(c, h)
        ref = await make_plan(c, h)
        doc, plan = await opened(c, h, rid), await opened(c, h, ref)
        folder = next(tmp_path.glob(f"runs/*/{rid}"))
        plan_folder = rollback.doc_dir(tmp_path, ref)
        names = {p.name for p in folder.iterdir()}
        plan_hash = {p.name: p.read_bytes() for p in plan_folder.rglob("*") if p.is_file()}
        await put(c, h, rid, body(doc, {"objective": [para("쓰던 글이다.")]}))
        await put(c, h, ref, body(plan, {"final_goal": [para("쓰던 목표다.")]}))
        added = {p.name for p in folder.iterdir()} - names
        assert added == {"editor_working.json", "draft_working.json"}
        now = {p.name: p.read_bytes() for p in plan_folder.rglob("*") if p.is_file()}
        assert set(now) - set(plan_hash) == {"editor_working.json"}
        assert all(now[k] == v for k, v in plan_hash.items())
        assert set(json.loads((folder / "draft_working.json").read_text("utf-8"))) == {
            "sections",
            "note",
            "base_version",
            "saved_at",
        }
    path = settings.config_dir / "editor.yaml"
    switch(path, False)
    async with client_for(rollback._build(settings, tmp_path)) as c:
        h = await staff(c)
        working = (await c.get(f"/v1/runs/{rid}/draft/working", headers=h)).json()["working"]
        assert working["sections"][0]["texts"] == ["쓰던 글이다."]
        assert (await c.get(f"/v1/docs/{ref}", headers=h)).json()["doc"]["version"] == 1
        assert len((await c.get("/v1/runs", headers=h)).json()["runs"]) == 1
        edit = {
            "base_version": doc["version"],
            "sections": [{"section": "objective", "texts": ["쓰던 글이다."]}],
        }
        r = await c.post(f"/v1/runs/{rid}/edits", headers=h, json=edit)
        assert r.status_code == 200, r.text  # 옛 화면이 버전을 올려도 — 다시 켜면 이어진다
    switch(path, True)
    async with client_for(rollback._build(settings, tmp_path)) as c:
        h = await staff(c)
        again = await opened(c, h, rid)
        assert again["version"] == doc["version"] + 1 and again["working"] is None
        assert texts(cell(again, "objective")) == ["쓰던 글이다."]
        assert texts(cell(await opened(c, h, ref), "final_goal")) == ["쓰던 목표다."]


# ── 한글 파일의 글 = 중립 문서의 글 ───────────────────────────
def hwpx_lines(data: bytes) -> list[str]:
    """한글 파일의 줄 — 본문 단락과 표 칸 안의 단락 모두."""
    lines = list(body_paragraphs(data))
    for table in tables(data):
        lines += [line for row in table for text in row for line in text.split("\n")]
    return [line.strip() for line in lines if line.strip()]


def bold_texts(data: bytes) -> list[str]:
    import io
    import zipfile

    zf = zipfile.ZipFile(io.BytesIO(data))
    header = Header(zf.read("Contents/header.xml").decode("utf-8"))
    xml = zf.read("Contents/section0.xml").decode("utf-8")
    runs = re.findall(r'<hp:run charPrIDRef="(\d+)"><hp:t>([^<]*)</hp:t></hp:run>', xml)
    return [html.unescape(t) for i, t in runs if header.bold(i)]


@pytest.mark.parametrize("form", [False, True], ids=["made", "form"])
async def test_proposal_file_says_what_the_editor_shows(tmp_path, form):
    async with client_for(editor_app(tmp_path, form=form)) as c:
        h = await staff(c)
        rid = await drafted(c, h)
        doc = await opened(c, h, rid)
        objective = cell(doc, "objective")["blocks"]
        bold = {
            "kind": "paragraph",
            "id": "n:2",
            "runs": [
                {"text": "고치면서 새로 넣은 문단에서 "},
                {"text": "손으로 굵게", "bold": True},
                {"text": " 표시한 말이 있다 <&>."},
            ],
        }
        edits = {
            "objective": [objective[-1], *objective[:-1], bold],  # 순서를 바꾸고 덧붙인다
            "title": [para("지어낸 배수 점검 방법 연구", cell(doc, "title")["blocks"][0]["id"])],
        }
        r = await post(c, h, rid, body(doc, edits))
        assert r.status_code == 200 and r.json()["notices"] == [], r.text
        doc = await opened(c, h, rid)
        for _ in range(2000):
            r = await c.post(f"/v1/runs/{rid}/final-review", json={}, headers=h)
            if r.status_code != 409:
                break
        assert r.status_code == 202, r.text
        from tests.entrypoints.test_projects_api import asyncio

        for _ in range(3000):
            state = (await c.get(f"/v1/runs/{rid}", headers=h)).json()
            if state["status"] == "final_reviewed":
                break
            await asyncio.sleep(0.01)
        r = await c.post(
            f"/v1/runs/{rid}/finalize",
            headers=h,
            json={"task_type": "applied", "utilization": ["software"]},
        )
        assert r.status_code == 200, r.text
        lines = hwpx_lines(r.content)
        for x in doc["cells"]:
            if x["state"] != "editable":
                continue
            order = []  # 문단 순서 — 칸 사이의 순서는 양식의 것이다
            for text in texts(x):
                at = next((i for i, line in enumerate(lines) if text in line), None)
                assert at is not None, (x["key"], text)
                if x["shape"] == "lines":
                    left = lines[at].replace(text, "").strip()
                    assert left in ("", "○", "-", "·"), lines[at]  # 문단 하나 = 줄 하나
                    order.append(at)
            assert order == sorted(order), x["key"]
        assert "손으로 굵게" in bold_texts(r.content)
        shown = [
            run["text"]
            for x in doc["cells"]
            if x["state"] == "editable"
            for b in x["blocks"]
            if b["kind"] == "paragraph"
            for run in b["runs"]
            if run["bold"]
        ]
        assert [t for t in shown if t not in bold_texts(r.content)] == []


def plan_form() -> bytes:
    """계획서와 같은 칸 이름의 가짜 양식 — 이 시험이 쓰는 칸만 있다(글은 지어낸 것)."""
    from hwpx.document import HwpxDocument

    doc = HwpxDocument.new()
    for line in ("[가짜 계획서]", "가짜 연구", " 연구", "가. 최종목표", "나. 연도별"):
        doc.add_paragraph(line)
    goals = doc.add_table(3, 4)
    for i, head in enumerate(("구분", "연구개발 목표", "연구개발 내용", "연구개발 범위")):
        goals.set_cell_text(0, i, head)
    doc.add_paragraph("다. 기타")
    doc.add_paragraph("업무분담")
    people_table = doc.add_table(3, 6)
    for i, head in enumerate(("구분", "소속", "직급", "성명", "담당업무", "참여율")):
        people_table.set_cell_text(0, i, head)
    doc.add_paragraph("맺음 단락")
    return doc.to_bytes()


@pytest.mark.parametrize("original", [False, True], ids=["outline", "form"])
async def test_plan_file_says_what_the_editor_shows(tmp_path, original):
    settings = editor_settings(tmp_path)
    if original:
        folder = settings.data_dir / "templates"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "bylaw_annex03_original.hwpx").write_bytes(plan_form())
    from rra.composition import build_api

    async with client_for(build_api(settings, sse_poll_sec=0.01)) as c:
        h = await staff(c)
        ref = await make_plan(c, h, {**PLAN_VALUES, "prior_research": []})
        doc = await opened(c, h, ref)
        table = cell(doc, "yearly_goals")["blocks"][0]
        table["rows"].append({"cells": {"year": "2차년도", "goal": "표에 <&> 넣은 글"}})
        edits = {
            "final_goal": [para("새로 쓴 첫 목표다."), *cell(doc, "final_goal")["blocks"]],
            "yearly_goals": [table],
            "project_title": [para("지어낸 계획서 이름")],
        }
        r = await post(c, h, ref, body(doc, edits))
        assert r.status_code == 200, r.text
        await assert_plan_file(c, h, ref, "original" if original else "outline")


async def assert_plan_file(c, h, ref, how: str):
    doc = await opened(c, h, ref)
    r = await c.get(f"/v1/docs/{ref}/hwpx", headers=h)
    assert r.status_code == 200, r.text
    assert r.headers["x-rra-form"] == how
    lines = hwpx_lines(r.content)
    whole = "\n".join(lines)
    for x in doc["cells"]:
        if x["state"] != "editable":
            continue
        for text in texts(x):
            assert text in whole, (x["key"], text)
        for b in x["blocks"]:
            if b["kind"] == "table":
                for row in b["rows"]:
                    assert all(v in whole for v in row["cells"].values()), x["key"]
            if b["kind"] == "choice":
                for o in b["options"]:
                    if o["key"] in b["selected"]:
                        assert o["label"] in whole
    goals = [i for t in texts(cell(doc, "final_goal")) for i, ln in enumerate(lines) if t in ln]
    assert goals == sorted(goals) and len(goals) == 3


# ── 큰 글·전부터 긴 글·기록 오류 ──────────────────────────────
async def test_a_cell_as_large_as_allowed_fits_and_more_is_told(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    allow = cell(doc, "method")["allow"]
    full = [para(f"{i:04d}" + "가" * 3000, f"n:{i}") for i in range(allow["max_blocks"])]
    r = await put(c, h, rid, body(doc, {"method": full}))
    assert r.status_code == 200, r.text
    assert len(texts(cell(await opened(c, h, rid), "method"))) == allow["max_blocks"]
    huge = {"content-length": str(7 * 1024 * 1024), "content-type": "application/json"}
    for method, tail in (("PUT", "working"), ("POST", "versions")):
        r = await c.request(
            method, f"/v1/editor/{rid}/{tail}", headers={**h, **huge}, content=b"{}"
        )
        assert (r.status_code, r.json()["code"]) == (413, "edit_too_large")
        assert "나눠" in r.json()["detail"]


@pytest.mark.parametrize("on", [True, False])
async def test_larger_limit_is_only_for_the_two_save_addresses(tmp_path, on):
    app = editor_app(tmp_path, on=on)
    ref = "20260101000000-aaaaaaaa"
    size = {"content-length": str(1024 * 1024), "content-type": "application/json"}
    ours = {("PUT", f"/v1/editor/{ref}/working"), ("POST", f"/v1/editor/{ref}/versions")}
    others = {
        ("POST", f"/v1/editor/{ref}/restore"),
        ("PATCH", f"/v1/editor/{ref}/working"),
        ("PUT", f"/v1/editor/{ref}/more/working"),
        ("PUT", f"/v1/runs/{ref}/draft/working"),
        ("POST", f"/v1/runs/{ref}/edits"),
        ("POST", "/v1/feedback"),
    }
    async with client_for(app) as c:
        for method, path in ours | others:
            r = await c.request(method, path, headers={**AUTH, **size}, content=b"{}")
            if on and (method, path) in ours:
                assert r.status_code != 413, path
            else:
                assert (r.status_code, r.json().get("code")) == (413, None), path


async def test_one_entry_is_dropped_only_from_the_leftovers(c):
    h = await staff(c)
    rid = await drafted(c, h)
    doc = await opened(c, h, rid)
    mine = body(doc, {"objective": [para("자동 저장한 글이다.")]}, screen="a", seq=1)
    out = (await put(c, h, rid, mine)).json()
    at = {"base_version": out["version"], "base_rev": out["rev"], "id": "l1"}
    for extra in ({}, {"what": "all"}, {"what": "working"}):
        r = await c.delete(f"/v1/editor/{rid}/working", headers=h, params={**at, **extra})
        assert (r.status_code, r.json()["code"]) == (422, "edit_rejected")
    assert texts(cell(await opened(c, h, rid), "objective")) == ["자동 저장한 글이다."]
    r = await c.delete(f"/v1/editor/{rid}/working", headers=h, params={**at, "what": "leftover"})
    assert r.status_code == 200


async def test_document_with_very_long_text_opens_and_the_rest_can_be_edited(c):
    h = await staff(c)
    long = "나" * 21_000
    ref = await make_plan(c, h, {**PLAN_VALUES, "effect_other": [long, "짧은 글"]})
    doc = await opened(c, h, ref)
    blocks = cell(doc, "effect_other")["blocks"]
    blocks[1]["runs"] = [{"text": "고친 짧은 글"}]
    r = await post(c, h, ref, body(doc, {"effect_other": blocks}))
    assert r.status_code == 200, r.text
    assert texts(cell(await opened(c, h, ref), "effect_other")) == [long, "고친 짧은 글"]


async def test_unreadable_record_is_told_and_disk_error_is_503(tmp_path, monkeypatch):
    app = rollback._build(editor_settings(tmp_path), tmp_path)
    async with client_for(app) as c:
        h = await staff(c)
        ref = await make_plan(c, h)
        doc = await opened(c, h, ref)
        mine = body(doc, {"final_goal": [para("자동 저장한 목표.")]}, screen="a", seq=1)
        assert (await put(c, h, ref, mine)).status_code == 200

        def fail(*a):
            raise OSError(24, "too many open files")

        with monkeypatch.context() as m:
            m.setattr("rra.adapters.editing.memo.read_json", fail)
            r = await put(c, h, ref, mine)
            assert (r.status_code, r.json()["code"]) == (503, "edit_unavailable")
        assert (await opened(c, h, ref))["working"]["cells"] == ["final_goal"]

        path = rollback.doc_dir(tmp_path, ref) / "editor_working.json"
        path.write_bytes(path.read_bytes()[:-30])
        now = await opened(c, h, ref)
        assert [n["code"] for n in now["notices"]] == ["memo_unreadable"]
        r = await put(c, h, ref, {**mine, "seq": 2, "base_rev": 1})  # 옛 번호를 쥔 화면
        assert r.status_code == 409
        assert (await post(c, h, ref, body(now, {"final_goal": [para("다시 쓴 목표.")]}))).json()[
            "saved"
        ]
        assert (await opened(c, h, ref))["notices"] == []
