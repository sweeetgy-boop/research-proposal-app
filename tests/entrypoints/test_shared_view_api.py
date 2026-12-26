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

import pytest

from rra.domain.rules import doc_lock
from rra.domain.rules import shared_view as sv
from tests.entrypoints.shared_crawl import crawl, doc_routes, text_of
from tests.entrypoints.test_projects_api import AUTH, client_for, make_app, staff
from tests.shared_samples import SAMPLES, marked

OWNER, OTHER = "E2E-0001", "E2E-0002"
FIXTURES = Path(__file__).parents[1] / "fixtures" / "shares"
KEYS, BODIES = FIXTURES / "response_keys.json", FIXTURES / "responses.json"
FEATURES = ("trends", "patents", "slides", "promo", "budget", "outcomes")
SCREENS = {"/v1/docs/{doc_id}", "/v1/shares/docs/{doc_id}"} | {
    f"/v1/{name}/{{doc_id}}" for name in FEATURES
}
KINDS = sorted(map(str, sv.RULES))
MEMO, PROJECT = "ZQMEMOK", "ZQPROJECTK"


@pytest.fixture
def app(tmp_path):
    return make_app(tmp_path)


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

    opened = [r for r in replies if r.method == "GET" and r.status == 200 and "{doc_id}" in r.path]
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
    assert [x for x in shown if x != (inbox, "문서 번호")] == []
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


# ── 주인·관리자는 그대로 ────────────────────────────────────
@pytest.mark.parametrize("kind", KINDS)
async def test_the_owner_and_the_admin_still_get_everything(people, kind):
    p = people
    m, ids, _ = await share(p, kind)
    for client, headers in ((p.a, p.ha), (p.admin, AUTH)):
        doc = (await client.get(f"/v1/docs/{ids['doc_id']}", headers=headers)).json()["doc"]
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
