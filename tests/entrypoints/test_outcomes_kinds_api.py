"""예상 성과의 종류·과제 분야 REST (ADR 0122) — 가짜 모드 앱. 외부 호출 없음, 자료는 지어낸 것.

종류를 **설정만으로** 더하기, 추천 없음·답 못 받음 구분, "확인 필요"가 응답에 없음, 분야 확인·
바꾸기·지우기와 순서, 남의 과제 404, 공유받은 사람은 기본 순서, 옛 문서, 설정에서 뺀 종류."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from rra.application.ports.outcome_field_store import FieldStoreUnreadable
from rra.domain.models.outcomes import OutcomesContent, OutcomesSettings
from rra.entrypoints.api.ext.outcomes import _ai_notice, _branch_views
from tests.entrypoints.test_outcomes_api import (
    IDEA,
    build,
    candidates,
    no_internal_ids,
    project_of,
    suggest,
)
from tests.entrypoints.test_projects_api import AUTH, TODAY, client_for, guest, new_run, staff

CONFIG = Path("config/outcomes.yaml")
VIDEO = {
    "key": "training_video",
    "label": "교육 영상",
    "rule": "지어낸 근거",
    "rule_note": "확인 필요 — 화면에 나가지 않는 기록",
    "max": 2,
    "guide": "현장 교육에 쓸 영상",
    "effect_line": "교육 영상 「{title}」",
    "use_line": "교육 영상 「{title}」 배포 검토",
    "checks": ["manual"],
    "report_group": "other_outcomes",
    "order": {"management": 1, "technology": 1},
}


@pytest.fixture
async def app(tmp_path):
    return build(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


def with_kinds(tmp_path, change):
    raw = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    change(raw["kinds"])
    return build(tmp_path, outcomes_yaml=yaml.safe_dump(raw, allow_unicode=True))


def field_url(pid: str) -> str:
    return f"/v1/outcomes/projects/{pid}/field"


def keys(view) -> list[str]:
    return [b["key"] for b in view["branches"]]


def branch(view, key) -> dict:
    return next(b for b in view["branches"] if b["key"] == key)


async def choose(c, h, view, chosen):
    return await c.put(
        f"/v1/outcomes/{view['doc_id']}/choices",
        headers=h,
        json={"base_version": view["version"], "chosen": chosen},
    )


async def test_every_kind_in_default_order_with_facts(client):
    h = await staff(client)
    view = await suggest(client, h, idea={**IDEA, "beneficiaries": "시설처"})
    assert keys(view) == [
        *("patent", "paper", "manual", "software", "regulation"),
        *("prototype", "facility", "utility_design", "decision", "other"),
    ]
    manual = branch(view, "manual")
    row = manual["candidates"][0]
    assert row["quote"] == IDEA["title_hint"] and row["basis"][0]["title"] == "가제"
    assert row["department"] == "시설처" and row["target"]
    assert row["similar"] == [] and row["no_similar"] is False and row["difference"] == ""
    empty = branch(view, "prototype")
    assert empty["candidates"] == [] and empty["failed"] is False and empty["notice"]
    assert branch(view, "other")["label"] == "기타" and branch(view, "other")["rule"] == ""
    assert view["field"] is None  # 과제가 없다
    assert view["others_notice"] is None
    text = json.dumps(view, ensure_ascii=False)
    assert "확인 필요" not in text and "가상설비관리규정" not in text and "없는 구절" not in text
    no_internal_ids(view)
    listed = (await client.get("/v1/outcomes", headers=h)).json()["docs"][0]
    assert listed["candidates"] == len(candidates(view))


async def test_department_is_blank_when_the_input_has_none(client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    rows = branch(view, "manual")["candidates"]
    assert rows and all(r["department"] == "" for r in rows)


async def test_a_new_kind_needs_only_the_config(tmp_path):
    app = with_kinds(tmp_path, lambda kinds: kinds.append(VIDEO))
    async with client_for(app) as c:
        h = await staff(c)
        rid = await new_run(c, h)
        view = await suggest(c, h, run_id=rid)
        assert keys(view)[-1] == "training_video"
        video = branch(view, "training_video")
        assert video["label"] == "교육 영상" and video["rule"] == "지어낸 근거"
        first = video["candidates"][0]
        assert first["quote"] and first["title"].endswith("교육 영상")
        r = await choose(c, h, view, ["training_video-1", "patent-1"])
        assert r.status_code == 200, r.text
        got = (await c.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
        assert got["chosen"] == ["patent-1", "training_video-1"]
        assert branch(got, "training_video")["candidates"][0]["chosen"] is True
        assert "확인 필요" not in json.dumps(got, ensure_ascii=False)
        pid = await project_of(c, h, rid)
        await c.put(field_url(pid), headers=h, json={"field": "management"})
        got = (await c.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
        assert keys(got)[0] == "training_video"  # order 도 설정에서


async def test_a_removed_kind_still_opens_with_its_saved_name(tmp_path):
    app = with_kinds(tmp_path, lambda kinds: kinds.append(VIDEO))
    async with client_for(app) as c:
        h = await staff(c)
        view = await suggest(c, h, idea=IDEA)
        desk = app.state.api_context.services["outcomes"]
        fewer = tuple(k for k in desk.settings.kinds if k.key not in ("training_video", "manual"))
        desk.settings = desk.settings.model_copy(update={"kinds": fewer})
        got = (await c.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
        assert keys(got)[-2:] == ["manual", "training_video"]
        assert branch(got, "training_video")["label"] == "교육 영상"
        assert candidates(got)


async def test_partial_failure_names_the_kinds(client):
    h = await staff(client)
    view = await suggest(client, h, idea={**IDEA, "limitation": "종류 실패 시험"})
    manual = branch(view, "manual")
    assert manual["failed"] is True and manual["notice"] is None
    assert branch(view, "patent")["failed"] is False and candidates(view)
    assert "매뉴얼·지침" in view["ai"]["notice"] and "특허" not in view["ai"]["notice"]


async def test_choices_accept_every_candidate_at_once(client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    every = [c["id"] for c in candidates(view)]
    r = await choose(client, h, view, every)
    assert r.status_code == 200 and set(r.json()["outcomes"]["chosen"]) == set(every)
    view = r.json()["outcomes"]
    assert (await choose(client, h, view, ["manual-9"])).status_code == 422
    r = await choose(client, h, view, [])
    assert r.json()["outcomes"]["chosen"] == []


async def test_shared_put_keeps_the_new_rows(client):
    h = await staff(client)
    view = await suggest(client, h, idea=IDEA)
    url = f"/v1/docs/{view['doc_id']}"
    doc = (await client.get(url)).json()["doc"]
    content = {**doc["content"], "more": [], "asked": [], "more_chosen": ["manual-1"]}
    r = await client.put(url, headers=h, json={"base_version": 1, "content": content})
    assert r.status_code == 200, r.text
    got = (await client.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
    assert got["chosen"] == ["manual-1"] and keys(got) == keys(view)


async def test_other_kinds_go_into_the_plan_too(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await suggest(client, h, run_id=rid)
    view = (await choose(client, h, view, ["manual-1"])).json()["outcomes"]
    r = await client.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
    plan = r.json()["doc"]
    body = {"plan_doc_id": plan["doc_id"], "base_version": plan["version"]}
    r = await client.post(f"/v1/outcomes/{view['doc_id']}/apply", headers=h, json=body)
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 2 and "applies" not in r.json()["outcomes"]["branches"][0]


async def test_documents_from_before_open_with_patent_and_paper(app, client):
    h = await staff(client)
    ctx = app.state.api_context
    view = await suggest(client, h, idea=IDEA)
    owner = ctx.projects.find_doc_owner(view["doc_id"])
    doc = ctx.projects.get_doc(owner, view["doc_id"])
    new = ("more", "more_chosen", "asked", "field_guess")
    old = {k: v for k, v in doc.content.items() if k not in new}
    old["candidates"] = [
        {k: v for k, v in c.items() if k not in ("quote", "department", "target")}
        for c in old["candidates"]
    ]
    ctx.projects.save_doc(owner, doc.id, base_version=1, content=old)
    got = (await client.get(f"/v1/outcomes/{doc.id}")).json()["outcomes"]
    assert keys(got) == ["patent", "paper"]
    titles = [c["title"] for c in candidates(got)]
    assert titles == [c["title"] for b in view["branches"][:2] for c in b["candidates"]]
    assert "다시 받으면" in got["others_notice"]


# ── 분야 ─────────────────────────────────────────────────
async def test_field_is_a_suggestion_until_confirmed(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await suggest(client, h, run_id=rid)
    field = view["field"]
    assert field["value"] is None and [o["label"] for o in field["options"]] == ["경영", "기술"]
    assert keys(view)[:3] == ["patent", "paper", "manual"]  # 짐작으로 순서를 바꾸지 않는다
    service = app.state.api_context.services["outcomes"]
    owner = app.state.api_context.projects.find_doc_owner(view["doc_id"])
    assert service.project_field(owner, pid) is None
    before = (await client.get(field_url(pid))).json()
    assert before["field"] is None and before["guess"] == field["guess"]

    for value, label, first in (("management", "경영", "regulation"), ("technology", "기술", "")):
        r = await client.put(field_url(pid), headers=h, json={"field": value})
        assert r.status_code == 200, r.text
        assert r.json()["field"] == value and r.json()["field_label"] == label
        assert r.json()["confirmed_on"] == TODAY.isoformat()
        got = (await client.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
        assert got["field"]["value"] == value and keys(got)[0] == (first or "patent")
        assert service.project_field(owner, pid) == value
        project = (await client.get(f"/v1/projects/{pid}")).json()["project"]
        assert project["outcomes"] == {"field": value, "field_label": label}
    assert keys(got)[1] == "prototype"

    r = await client.put(field_url(pid), headers=h, json={"field": None})
    assert r.status_code == 200 and r.json()["field"] is None
    got = (await client.get(f"/v1/outcomes/{view['doc_id']}")).json()["outcomes"]
    assert keys(got) == keys(view) and got["field"]["value"] is None


async def test_field_input_is_strict(client):
    h = await staff(client)
    pid = await project_of(client, h, await new_run(client, h))
    for body in ({}, {"field": "sports"}, {"field": "management", "x": 1}, {"field": ""}):
        assert (await client.put(field_url(pid), headers=h, json=body)).status_code == 422, body
    assert (await client.get(field_url(pid))).json()["field"] is None


async def test_field_of_another_persons_project_is_404(app):
    async with client_for(app) as a, client_for(app) as b, client_for(app) as g:
        ha, hb, hg = await staff(a, "E2E-0001"), await staff(b, "E2E-0002"), await guest(g)
        pid = await project_of(a, ha, await new_run(a, ha))
        await a.put(field_url(pid), headers=ha, json={"field": "management"})
        for c, h in ((b, hb), (g, hg)):
            assert (await c.get(field_url(pid))).status_code == 404
            r = await c.put(field_url(pid), headers=h, json={"field": "technology"})
            assert r.status_code == 404
        assert (await a.get(field_url(pid))).json()["field"] == "management"
        async with client_for(app) as nobody:
            assert (await nobody.get(field_url(pid))).status_code == 401
            assert (await nobody.get(field_url(pid), headers=AUTH)).status_code == 200  # 관리자


async def test_shared_reader_sees_default_order_and_no_field(app):
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a, "E2E-0001"), await staff(b, "E2E-0002")
        rid = await new_run(a, ha)
        view = await suggest(a, ha, run_id=rid)
        r = await choose(a, ha, view, ["manual-1", "patent-1"])
        assert r.status_code == 200, r.text
        pid = await project_of(a, ha, rid)
        await a.put(field_url(pid), headers=ha, json={"field": "management"})
        ctx = app.state.api_context
        ctx.doc_access.clear()
        ctx.add_doc_access("test_access", lambda doc, who: True)
        got = (await b.get(f"/v1/outcomes/{view['doc_id']}", headers=hb)).json()["outcomes"]
        assert got["shared"] is True and got["field"] is None and got["others_notice"] is None
        # 고른 것이 있는 종류만, 분야와 무관한 기본 순서로 (ADR 0123)
        assert keys(got) == [k for k in keys(view) if k in ("patent", "manual")]
        assert (await b.get(field_url(pid), headers=hb)).status_code == 404


async def test_field_store_trouble_is_409_and_lists_still_open(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    pid = await project_of(client, h, rid)
    view = await suggest(client, h, run_id=rid)

    def broken(*_a, **_k):
        raise FieldStoreUnreadable()

    app.state.api_context.services["outcomes"].fields.store.get = broken
    assert (await client.get(field_url(pid))).status_code == 409
    r = await client.put(field_url(pid), headers=h, json={"field": "management"})
    assert r.status_code == 409
    got = await client.get(f"/v1/outcomes/{view['doc_id']}")
    assert got.status_code == 200 and got.json()["outcomes"]["field"]["value"] is None
    project = await client.get(f"/v1/projects/{pid}")
    assert project.status_code == 200 and "outcomes" not in project.json()["project"]


def test_a_searched_kind_without_an_answer_is_shown_as_not_checked():
    """특허·논문 호출은 됐지만 논문의 답이 빠진 문서 — "추천 없음"이 아니라 확인하지 못함."""
    asked = [
        {"key": "patent", "label": "특허", "ok": True},
        {"key": "paper", "label": "논문", "ok": False, "reason": "invalid"},
    ]
    content = OutcomesContent.model_validate({"asked": asked, "ai": {"ok": True}})
    views = {v["key"]: v for v in _branch_views(OutcomesSettings(), content, None)}
    assert (views["patent"]["failed"], bool(views["patent"]["notice"])) == (False, True)
    assert (views["paper"]["failed"], views["paper"]["notice"]) == (True, None)
    assert "논문" in _ai_notice(content)
    # 물은 것이 모두 빠졌어도 안내가 있다
    asked[0].update(ok=False, reason="invalid")
    content = OutcomesContent.model_validate({"asked": asked, "ai": {"ok": True}})
    assert "특허" in _ai_notice(content)
