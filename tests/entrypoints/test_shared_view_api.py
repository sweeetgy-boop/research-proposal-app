"""공유 노출 전수 시험 (ADR 0125) — 모든 문서 종류 × 문서 번호를 받는 모든 경로(라우트 표에서 뽑음)
를 공유받은 사번 계정으로 직접 부르고, 저장된 칸마다 넣어 둔 표식이 허용한 것 말고 나오는지 본다.
한글 파일·PPTX 는 풀어서 모든 부분을 본다. 자료는 모두 지어낸 것이다.

보낼 칸을 일부러 바꿨다면 `RRA_WRITE_SHARED_KEYS=1 pytest tests/entrypoints/test_shared_view_api.py`
로 고정 자료(`tests/fixtures/shares/`)를 다시 쓰고, 늘어난 칸을 눈으로 확인한다."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import fastapi.routing
import pytest
from fastapi import HTTPException
from pydantic import BaseModel

from rra.domain.rules import doc_lock
from rra.domain.rules import shared_view as sv
from rra.domain.rules.project_docs import OWNER_ONLY_KINDS
from tests.entrypoints.shared_crawl import (
    NOT_PROBED,
    crawl,
    doc_routes,
    free_bodies,
    probe,
    probe_routes,
    text_of,
)
from tests.entrypoints.test_projects_api import AUTH, client_for, make_app, new_run, staff
from tests.shared_samples import SAMPLES, marked

OWNER, OTHER = "E2E-0001", "E2E-0002"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "shares"
KEYS, BODIES = FIXTURES / "response_keys.json", FIXTURES / "responses.json"
FEATURES = ("trends", "patents", "slides", "promo", "budget", "outcomes", "final-reports")
SCREENS = {"/v1/docs/{doc_id}", "/v1/shares/docs/{doc_id}"} | {
    f"/v1/{name}/{{doc_id}}" for name in FEATURES
}
KINDS = sorted(map(str, sv.RULES))
MEMO, PROJECT = "ZQMEMOK", "ZQPROJECTK"


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path, turn_on=("final_report", "editor.ai"))


@pytest.fixture
async def people(app):
    async with client_for(app) as a, client_for(app) as b, client_for(app) as adm:
        yield SimpleNamespace(
            app=app,
            ctx=app.state.api_context,
            a=a,
            ha=await staff(a, OWNER),
            b=b,
            hb=await staff(b, OTHER),
            admin=adm,
        )


async def share(p, kind: str, *, level: str = "comment", extra: bool = False, meta=None):
    """표식 문서를 저장하고 공유한다 → (표식, 번호들, 숨길 값)."""
    r = await p.a.post("/v1/projects", headers=p.ha, json={"title": PROJECT})
    pid = r.json()["project"]["id"]
    owner = p.ctx.projects.find_project_owner(pid)
    m = marked(kind, p.ctx.forms, extra=extra)
    doc = p.ctx.projects.create_doc(
        owner,
        kind=kind,
        title="지어낸 문서",
        project_id=pid,
        form_id=SAMPLES[kind].form_id,
        content=m.content,
        meta={**m.meta, **(meta or {})},
    )
    body = {"doc_id": doc.id, "staff_no": OTHER, "level": level, "memo": MEMO}
    r = await p.a.post("/v1/shares", headers=p.ha, json=body)
    assert r.status_code == 201, r.text
    ids = {"doc_id": doc.id, "project_id": pid, "share_id": r.json()["share"]["id"]}
    say = {"item_key": "whole", "body": "주인의 의견"}
    r = await p.a.post(f"/v1/shares/docs/{doc.id}/comments", headers=p.ha, json=say)
    ids |= {"comment_id": r.json()["comment"]["id"], "run_id": "20200101000000-deadbeef"}
    secrets = {
        pid: "과제 번호",
        owner: "소유자 키",
        OWNER: "사번",
        MEMO: "메모",
        PROJECT: "과제 제목",
    }
    return m, ids, secrets


def leaks(replies, m, secrets) -> list[tuple[str, str]]:
    marks = {**m.hidden, **secrets, "zz_extra": "모르는 칸"}
    return [(r.name, name) for r in replies for t, name in marks.items() if t in r.text]


def steady(value, ids):
    """만들 때마다 달라지는 번호·시각을 고정한다."""
    text = json.dumps(value, ensure_ascii=False).replace(ids["doc_id"], "d-000000000001")
    return json.loads(re.sub(r'("(?:updated_at|created_at)": )"[^"]*"', r'\1"2026-12-26"', text))


def saved_as(path: Path, kind: str, now):
    """고정해 둔 값. `RRA_WRITE_SHARED_KEYS` 면 지금 값으로 다시 쓴다."""
    saved = json.loads(path.read_text("utf-8")) if path.exists() else {}
    if os.environ.get("RRA_WRITE_SHARED_KEYS"):
        saved[kind] = now
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    return saved.get(kind)


def key_paths(value, prefix: str = "") -> set[str]:
    if isinstance(value, dict):
        return set().union(
            *({f"{prefix}{k}"} | key_paths(v, f"{prefix}{k}.") for k, v in value.items())
        )
    if isinstance(value, list):
        return set().union(*(key_paths(v, f"{prefix[:-1]}[].") for v in value)) if value else set()
    return set()


# ── 전수 ──────────────────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_nothing_hidden_leaves_and_the_fields_are_pinned(people, kind):
    p = people
    m, ids, secrets = await share(p, kind)
    replies = await crawl(p.app, p.b, p.hb, ids)
    assert {(r.method, r.path) for r in replies} >= set(doc_routes(p.app))  # 빠진 경로가 없다
    assert [r.name for r in replies if r.status >= 500 and "facts" not in r.path] == []
    assert leaks(replies, m, secrets) == []

    opened = [
        r
        for r in replies
        if r.method == "GET" and r.status == 200 and "{doc_id}" in r.path and "probe" not in r.query
    ]
    text = "\n".join(r.text for r in opened)
    missing = [name for t, name in m.visible.items() if t not in text]
    assert [x for x in missing if not x.startswith("meta.")] == []  # 보일 것은 보인다

    found = {r.name: sorted(key_paths(r.json)) for r in opened if r.json is not None}
    received = next(r for r in replies if r.path == "/v1/shares/received")
    found[received.name] = sorted(key_paths(received.json))
    found["files"] = sorted(r.name for r in opened if r.json is None)
    assert found == saved_as(KEYS, kind, found), "공유 응답의 칸이 바뀌었습니다 — 보내도 되나요?"

    # 공용 응답(`/v1/docs`)의 표식은 모두 화면 응답이나 내려받는 파일에도 있다 = 볼 수 있는 것만
    screen = "\n".join(r.text for r in opened if r.path != "/v1/docs/{doc_id}")
    raw = next(r.text for r in opened if r.path == "/v1/docs/{doc_id}")
    if kind != "self_check":  # 이 화면은 공용 응답을 그대로 읽는다 — 웹 시험이 본다
        assert set(re.findall(r"ZQ\d+K", raw)) <= set(re.findall(r"ZQ\d+K", screen))

    # 웹 시험(web/src/features/shares/responses.test.tsx)이 그대로 그려 보는 실제 응답
    screens = {r.path: steady(r.json, ids) for r in opened if r.path in SCREENS}
    if kind == "budget_estimate":  # 화면이 함께 읽는 비목 설정
        screens["/v1/budget/config"] = (await p.b.get("/v1/budget/config")).json()
    assert screens == saved_as(BODIES, kind, screens)


@pytest.mark.parametrize("kind", KINDS)
async def test_unknown_stored_fields_never_leave_and_revoking_closes(people, kind):
    p = people
    m, ids, secrets = await share(p, kind, level="view", extra=True)
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    assert leaks(replies, m, secrets) == []

    await p.a.delete(f"/v1/shares/{ids['share_id']}", headers=p.ha)
    after = await crawl(p.app, p.b, p.hb, ids, write=False)
    everything = {**m.marks, **secrets, ids["doc_id"]: "문서 번호"}
    # 목록·파일의 자기 자신 주소 말고는 아무 흔적도 없다
    shown = [(r.name, n) for r in after for t, n in everything.items() if t in r.text]
    inbox = "GET /v1/notifications"  # 공유받았다는 알림은 남는다(링크만, 열면 404)
    assert [x for x in shown if (x[0].split("?")[0], x[1]) != (inbox, "문서 번호")] == []
    assert {r.status for r in after if "{doc_id}" in r.path} <= {403, 404}


async def test_a_deleted_document_leaves_nothing(people):
    p = people
    m, ids, secrets = await share(p, "research_plan")
    await p.a.delete(f"/v1/docs/{ids['doc_id']}", headers=p.ha)
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    assert [
        (r.name, n) for r in replies for t, n in {**m.marks, **secrets}.items() if t in r.text
    ] == []
    assert {r.status for r in replies if "{doc_id}" in r.path} <= {403, 404}


async def test_a_locked_document_shows_only_the_notice(people):
    p = people
    m, ids, secrets = await share(p, "report")
    owner = p.ctx.projects.find_doc_owner(ids["doc_id"])
    doc = p.ctx.projects.get_doc(owner, ids["doc_id"])
    locked = doc.model_copy(update={"meta": doc_lock.with_needs(doc.meta, "reports.unknown")})
    p.ctx.projects.store.save_doc(locked)
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    assert [
        (r.name, n) for r in replies for t, n in {**m.marks, **secrets}.items() if t in r.text
    ] == []
    assert (await p.b.get(f"/v1/docs/{ids['doc_id']}")).status_code == 409


# ── 빠뜨린 경로가 없다 ──────────────────────────────────────
# 처리 함수까지 가지 못하는 경로와 까닭 — 늘리지 않는다(아래 실패 글을 먼저 따른다)
NOT_ENTERED = {
    ("POST", "/v1/promo/admin/disclosure"): "관리자만 — 두 칸 가운데 하나만 받는다(받은 사람 403)",
}
HOW_TO = (
    "공유 점검이 이 경로의 처리 함수까지 부르지 못했습니다. 요청 칸이 정해진 꼴만 받으면 "
    "tests/entrypoints/shared_crawl.py 의 SHAPED 에 그 칸 이름과 꼴에 맞는 값을 적습니다. "
    "문서 번호가 들어갈 칸에는 고정값을 적지 마십시오."
)


async def test_every_v1_route_is_probed_with_the_shared_document(people, monkeypatch):
    """칸이 있는 모든 `/v1` 경로가 공유 문서 번호로 **처리 함수까지** 불린다. 새 경로가 형식
    검사에서 되돌아가면(= 새는지 볼 수 없으면) 실패한다. 본문을 읽기 전에 막는 경로
    (`api/gated.py`)는 처리 함수에 닿지 않고 403 으로 끝나는지를 본다."""
    p = people
    entered = set()
    real = fastapi.routing.run_endpoint_function

    async def spy(*, dependant, **kw):
        entered.add(dependant.call)
        return await real(dependant=dependant, **kw)

    monkeypatch.setattr(fastapi.routing, "run_endpoint_function", spy)
    _, ids, _ = await share(p, "report")
    replies = await probe(p.app, p.b, p.hb, ids)
    table = {
        (method, r.path): r.endpoint
        for r in p.app.routes
        if r.path.startswith("/v1")
        and hasattr(r, "endpoint")
        # 스위치가 꺼진 기능의 주소는 틀이 늘 404 로 답한다(`ext.block_prefixes`) — 볼 것이 없다
        and r.endpoint.__qualname__ != "block_prefixes.<locals>.gone"
        for method in (r.methods or ()) - {"HEAD"}
    }
    listed = {
        (m, path) for path, ops in p.app.openapi()["paths"].items() for m in map(str.upper, ops)
    }
    assert set(table) <= listed, (
        "/v1 경로를 include_in_schema=False 로 숨기지 않습니다(점검이 못 봅니다)."
    )
    wanted = {(m, path) for m, path, _ in probe_routes(p.app)}
    assert {(r.method, r.path) for r in replies} == wanted
    gated = {r.endpoint for r in p.app.routes if getattr(r, "gated", False)}
    barred = {k for k in wanted if table[k] in gated}
    assert {r.status for r in replies if (r.method, r.path) in barred} <= {403}
    assert not gated & entered
    missed = {k for k in wanted - barred if table[k] not in entered}
    assert missed == set(NOT_ENTERED), HOW_TO
    assert set(NOT_PROBED) <= set(table)


# 이름 없는 칸을 가진 본문 — 점검이 문서 번호를 넣을 수 없어 사람이 한 번 보고 적는다. 모두
# 저장·점검할 **내용**이거나 주인의 것만 찾는 칸이다(문서를 여는 번호로 쓰지 않는다)
FREE_BODIES = {
    ("POST", "/v1/ideas/structure/merge"): ["body.answers", "body.fields"],
    ("POST", "/v1/runs"): ["body.idea_versions[].fields"],
    ("PUT", "/v1/runs/{run_id}/draft/working"): ["body.sections[]"],
    ("POST", "/v1/runs/{run_id}/sections/{key}/answers"): ["body.answers"],
    ("POST", "/v1/runs/{run_id}/figures/{figure_id}"): ["body.texts"],
    ("POST", "/v1/projects/{project_id}/docs"): ["body.content"],
    ("PUT", "/v1/docs/{doc_id}"): ["body.content"],
    ("POST", "/v1/budget/{doc_id}/ai/suggest"): ["body.budget"],
    ("PUT", "/v1/budget/{doc_id}"): ["body.budget"],
    ("POST", "/v1/budget/{doc_id}/compute"): ["body.budget"],
    ("POST", "/v1/outcomes/ai/suggest"): ["body.idea"],  # ② 입력 글
    ("POST", "/v1/patents/{doc_id}/check"): ["body.sections"],
    ("POST", "/v1/plans/{doc_id}/budget"): ["body.budget"],
    # {보고서 번호: 단계} — 부르는 사람의 과제에 있는 보고서만 받는다(`save_report_phases`)
    ("POST", "/v1/promo/ai/draft"): ["body.report_phases"],
    ("PUT", "/v1/refine/{doc_id}/decisions"): ["body.decisions"],
    # 표 칸의 글 — 문서는 경로의 번호로만 찾고 주인만 연다 (ADR 0132)
    ("PUT", "/v1/editor/{ref}/working"): ["body.cells[].blocks[].rows[].cells"],
    ("POST", "/v1/editor/{ref}/versions"): ["body.cells[].blocks[].rows[].cells"],
}
# 꺼진 채 나가는 기능 — 이 파일의 앱은 켜고 본다 (ADR 0137)
FREE_BODIES_SWITCHED_ON = {
    ("PUT", "/v1/final-reports/{doc_id}"): ["body.content"],
}


async def test_bodies_without_named_fields_are_listed(people):
    assert free_bodies(people.app) == FREE_BODIES | FREE_BODIES_SWITCHED_ON, (
        "본문에 이름 없는 칸(dict)이 있으면 공유 점검이 문서 번호를 넣어 볼 수 없습니다. "
        "칸을 이름과 형이 있는 모델로 바꾸십시오. 문서를 여는 번호로 쓰지 않는 내용 칸이면 "
        "FREE_BODIES 에 적습니다."
    )


@pytest.mark.parametrize("how", ["path", "query", "body", "list"])
async def test_a_leaky_route_with_an_unfamiliar_name_is_caught(people, how):
    """점검 자체의 시험 — 칸 이름에 '문서'가 없는 새 경로가 저장 원문을 그대로 돌려주면 잡힌다."""
    p = people

    class Peek(BaseModel):
        item: str = ""
        picks: list[str] = []

    def raw(item: str) -> dict:
        owner = p.ctx.projects.find_doc_owner(item)
        if owner is None:
            raise HTTPException(404)
        return p.ctx.projects.get_doc(owner, item).content

    if how == "path":
        p.app.add_api_route("/v1/trends/selftest-peek/{item_id}", lambda item_id: raw(item_id))
    elif how == "query":
        p.app.add_api_route("/v1/trends/selftest-peek/one", lambda which: raw(which))
    else:

        def post(body: Peek):
            return raw(body.item if how == "body" else body.picks[0])

        post.__annotations__["body"] = Peek
        p.app.add_api_route("/v1/trends/selftest-peek", post, methods=["POST"])
    p.app.openapi_schema = None  # 라우트 표를 다시 만든다
    m, ids, secrets = await share(p, "trend_report")
    found = leaks(await crawl(p.app, p.b, p.hb, ids), m, secrets)
    assert {name for name, _ in found if "selftest-peek" not in name} == set()
    assert any("selftest-peek" in name for name, _ in found)


# ── 새 저장 칸 — 시험 자료와 저장 모델을 견준다 ───────────────────
async def test_app_made_documents_have_no_unlisted_top_fields(people):
    """앱이 실제로 만든 문서의 맨 위 칸이 모두 시험 자료에 있다(사전 그대로 저장하는 종류)."""
    p = people
    rid = await new_run(p.a, p.ha)
    made = {}
    for url, body in (
        ("/v1/feasibility/ai/review", {"run_id": rid}),
        ("/v1/feasibility/ai/self-check", {"run_id": rid}),
        ("/v1/plans/ai/from-proposal", {"run_id": rid}),
        ("/v1/budget", {"run_id": rid}),
    ):
        r = await p.a.post(url, headers=p.ha, json=body)
        assert r.status_code in (200, 201), r.text
    owner = p.ctx.projects.find_project_owner(
        (await p.a.get(f"/v1/runs/{rid}/project")).json()["project"]["id"]
    )
    for doc in p.ctx.projects.list_docs(owner):
        made[doc.kind] = doc
    plan = made["research_plan"].id
    r = await p.a.post(f"/v1/plans/{plan}/ai/self-eval", headers=p.ha)
    assert r.status_code in (200, 201), r.text
    for doc in p.ctx.projects.list_docs(owner):
        made[doc.kind] = doc
    kinds = {"feasibility_review", "self_check", "research_plan", "plan_self_eval"}
    assert set(made) == kinds | {"budget_estimate"}
    for kind, doc in made.items():
        sample = SAMPLES[kind]
        where = f"{kind}: tests/shared_samples.SAMPLES 에 이 저장 칸을 더합니다."
        assert set(doc.content) <= set(sample.content), where
        assert set(doc.meta) <= set(sample.meta), where
        source = doc.content.get("source") or {}
        assert set(source) <= set(sample.content.get("source") or {}), where


# ── 주인·관리자는 그대로 ────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_the_owner_and_the_admin_still_get_everything(people, kind):
    p = people
    m, ids, _ = await share(p, kind)
    for client, headers in ((p.a, p.ha), (p.admin, AUTH)):
        doc = (await client.get(f"/v1/docs/{ids['doc_id']}", headers=headers)).json()["doc"]
        if kind in OWNER_ONLY_KINDS and client is p.admin:  # 관리자에게도 거른 것만
            assert doc["meta"] == {} and doc["content"] != m.content
            assert "src1" not in json.dumps(doc["content"])
        else:
            assert doc["content"] == m.content and doc["meta"] == m.meta
        assert doc["shared"] is False and doc["project"]["title"] == PROJECT
        assert set(doc) >= {"status", "files", "latest_version", "created_at"}


# ── 대표호봉·참여율은 보인다 (소유자 결정) ─────────────────────
async def test_salary_base_and_rate_reach_the_receiver(people):
    p = people
    _, ids, _ = await share(p, "budget_estimate")
    url = f"/v1/budget/{ids['doc_id']}"
    row = (await p.b.get(url)).json()["budget"]["input"]["internal"][0]
    assert (row["base"], row["rate"]) == ("5123", "37")
    items = (await p.b.get(f"/v1/shares/docs/{ids['doc_id']}")).json()["items"]
    text = "\n".join(i["text"] for i in items)
    assert "대표호봉(월) 5,123천원" in text and "참여율 37%" in text

    m, ids, _ = await share(p, "research_plan")
    replies = await crawl(p.app, p.b, p.hb, ids, write=False, lists=False)
    row = m.content["values"]["cost_labor_internal"][0]
    for path in ("/v1/docs/{doc_id}", "/v1/docs/{doc_id}/hwpx", "/v1/shares/docs/{doc_id}"):
        text = next(r.text for r in replies if r.path == path and r.status == 200)
        assert row["base"] in text and row["rate"] in text, path


# ── 닫히는 쪽 ───────────────────────────────────────────────
async def test_a_broken_rule_shows_nothing(people, monkeypatch):
    p = people
    m, ids, secrets = await share(p, "slides")

    def broken(_doc, _forms):
        raise RuntimeError(next(iter(m.marks)))

    monkeypatch.setitem(sv.RULES, "slides", broken)
    r = await p.b.get(f"/v1/docs/{ids['doc_id']}")
    assert r.status_code == 200 and r.json()["doc"]["content"] == {}
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    assert [
        (r.name, n) for r in replies for t, n in {**m.marks, **secrets}.items() if t in r.text
    ] == []


async def test_a_kind_without_a_rule_is_closed_and_cannot_be_shared(people, monkeypatch):
    p = people
    m, ids, _ = await share(p, "slides")
    monkeypatch.delitem(sv.RULES, "slides")
    replies = await crawl(p.app, p.b, p.hb, ids, write=False)
    assert [(r.name, n) for r in replies for t, n in m.marks.items() if t in r.text] == []
    body = {"doc_id": ids["doc_id"], "staff_no": OTHER, "level": "view"}
    r = await p.a.post("/v1/shares", headers=p.ha, json=body)
    assert r.status_code == 422 and "공유할 수 없습니다" in r.json()["detail"]


@pytest.mark.parametrize("kind", ["expected_outcomes", "research_plan", "slides", "trend_report"])
async def test_the_rule_holds_when_the_feature_is_off(tmp_path, kind):
    names = {"expected_outcomes": "outcomes", "research_plan": "plans", "trend_report": "trends"}
    from tests.entrypoints.test_projects_api import make_settings

    make = make_settings(tmp_path)
    path = make.config_dir / f"{names.get(kind, kind)}.yaml"
    path.write_text("enabled: false\n", encoding="utf-8")
    from rra.composition import build_api

    app = build_api(make, sse_poll_sec=0.01)
    async with client_for(app) as a, client_for(app) as b:
        p = SimpleNamespace(app=app, ctx=app.state.api_context, a=a, b=b)
        p.ha, p.hb = await staff(a, OWNER), await staff(b, OTHER)
        m, ids, secrets = await share(p, kind)
        replies = await crawl(app, b, p.hb, ids, write=False)
        assert leaks(replies, m, secrets) == []
        assert any(r.path == "/v1/docs/{doc_id}" and r.status == 200 for r in replies)


# ── 의견은 남는다 ───────────────────────────────────────────
async def test_a_comment_on_a_vanished_item_moves_to_the_whole_document(people):
    p = people
    _, ids, _ = await share(p, "report")
    url = f"/v1/shares/docs/{ids['doc_id']}/comments"
    owner = p.ctx.projects.find_doc_owner(ids["doc_id"])
    shares = p.ctx.services["shares"]
    first = shares.store.comments(ids["doc_id"])[0]
    ghost = first.model_copy(update={"id": "c-0123456789ab", "item_key": "ghost_item"})
    shares.store.save_comment(ghost)
    assert owner == first.author
    mine = (await p.a.get(url, headers=p.ha)).json()["comments"]
    theirs = (await p.b.get(url)).json()["comments"]
    admins = (await p.admin.get(url, headers=AUTH)).json()["comments"]
    assert {c["item_key"] for c in mine} == {"whole", "ghost_item"}
    assert {c["item_key"] for c in admins} == {"whole", "ghost_item"}
    assert len(theirs) == len(mine) == 2 and {c["item_key"] for c in theirs} == {"whole"}


# ── 걸러 낸 자리가 틀린 말이 되지 않는다 ───────────────────────
@pytest.mark.parametrize(
    ("kind", "url", "gone"),
    [
        ("patent_spec", "patents", ["찾은 문제가 없습니다"]),
        ("prior_art", "patents", ["검색식(쓴 검색어)"]),
        ("trend_report", "trends", ["자료원별"]),
    ],
)
async def test_a_shared_file_does_not_state_what_was_removed(people, kind, url, gone):
    """빈 점검 결과가 "문제가 없습니다"로, 빈 검색 기록이 "0건"으로 읽히지 않게 항목째 뺀다."""
    p = people
    _, ids, _ = await share(p, kind)
    path = f"/v1/{url}/{ids['doc_id']}/hwpx"
    theirs = text_of(await p.b.get(path))
    assert "ZQ" in theirs and not [line for line in gone if line in theirs]
