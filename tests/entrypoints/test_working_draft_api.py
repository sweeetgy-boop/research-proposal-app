"""④ 임시 저장(작업 사본)과 ⑤ 최종 검토 — 바뀐 것이 없는 사본은 "저장하지 않은 편집" 이 아니다.

2026-12-14 운영: ④ 에서 편집 칸을 열었다 닫기만 해도(또는 고쳤다 되돌려도) 사본이 서버에 남아 ⑤ 가
"저장하지 않은 임시 편집이 있습니다" 로 막혔다. 지금 버전과 같은 글이면 사본을 두지 않고 있던 것도
지운다. 임시 저장·설계도가 없는 것은 오류가 아니다(200 + null).
"""

from __future__ import annotations

import httpx
import pytest

from rra.domain.models import Section, Sentence
from rra.domain.rules.versions import working_changes_nothing
from tests.entrypoints.test_api import AUTH, SLOTS, build


@pytest.fixture
async def client():
    app, assistant = build()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    ) as c:
        c.assistant = assistant  # type: ignore[attr-defined]
        yield c


async def _drafted(c) -> tuple[str, dict]:
    r = await c.post("/v1/runs", json=SLOTS, headers=AUTH)
    assert r.status_code == 202, r.text
    rid = r.json()["run_id"]
    await c.assistant.manager.wait("local", rid)
    draft = (await c.get(f"/v1/runs/{rid}/draft", headers=AUTH)).json()
    return rid, draft


def _texts(draft: dict, key: str) -> list[str]:
    return [s["text"] for sec in draft["sections"] if sec["key"] == key for s in sec["sentences"]]


async def _has_working(c, rid) -> bool:
    return (await c.get(f"/v1/runs/{rid}", headers=AUTH)).json()["flow"]["has_working"]


async def test_opening_a_section_editor_without_changes_leaves_no_working_copy(client):
    rid, draft = await _drafted(client)
    same = {
        "sections": [{"section": "method", "texts": _texts(draft, "method")}],
        "base_version": 1,
    }
    r = await client.put(f"/v1/runs/{rid}/draft/working", json=same, headers=AUTH)
    assert r.status_code == 200 and r.json()["saved"] is False
    assert await _has_working(client, rid) is False
    r = await client.get(f"/v1/runs/{rid}/draft/working", headers=AUTH)
    assert r.status_code == 200 and r.json()["working"] is None
    # 모든 섹션을 그대로 보내도(화면의 임시 저장 모양) 같다
    everything = {
        "sections": [
            {"section": sec["key"], "texts": [s["text"] for s in sec["sentences"]]}
            for sec in draft["sections"]
        ],
        "base_version": 1,
    }
    r = await client.put(f"/v1/runs/{rid}/draft/working", json=everything, headers=AUTH)
    assert r.json()["saved"] is False and await _has_working(client, rid) is False


async def test_reverting_an_edit_removes_the_working_copy_that_was_saved(client):
    rid, draft = await _drafted(client)
    edited = {"sections": [{"section": "method", "texts": ["고친 방법 문장."]}], "base_version": 1}
    r = await client.put(f"/v1/runs/{rid}/draft/working", json=edited, headers=AUTH)
    assert r.json()["saved"] is True and await _has_working(client, rid) is True
    # 최종 검토·마무리는 실제 편집이 있을 때만 막힌다
    r = await client.post(f"/v1/runs/{rid}/final-review", headers=AUTH)
    assert r.status_code == 409 and "임시" in r.json()["detail"]
    back = {
        "sections": [{"section": "method", "texts": _texts(draft, "method")}],
        "base_version": 1,
    }
    r = await client.put(f"/v1/runs/{rid}/draft/working", json=back, headers=AUTH)
    assert r.json()["saved"] is False and await _has_working(client, rid) is False
    r = await client.post(f"/v1/runs/{rid}/final-review", headers=AUTH)
    assert "임시" not in r.json().get("detail", "")  # 더는 임시 편집 때문에 막히지 않는다


async def test_run_status_reports_the_unsaved_edit_so_the_screen_can_offer_actions(client):
    """화면(⑤·⑥)은 한 건 조회의 flow.has_working 으로 안내를 보인다 — 종전에는 늘 false 였다."""
    rid, _ = await _drafted(client)
    assert await _has_working(client, rid) is False
    edited = {"sections": [{"section": "method", "texts": ["고친 방법 문장."]}], "base_version": 1}
    await client.put(f"/v1/runs/{rid}/draft/working", json=edited, headers=AUTH)
    assert await _has_working(client, rid) is True
    await client.request("DELETE", f"/v1/runs/{rid}/draft/working", headers=AUTH)
    assert await _has_working(client, rid) is False


async def test_missing_outline_is_not_an_error(client):
    rid, _ = await _drafted(client)
    r = await client.get(f"/v1/runs/{rid}/outline", headers=AUTH)
    assert r.status_code == 200 and r.json()["outline"] is None
    assert (
        await client.get("/v1/runs/20990101000000-00000000/outline", headers=AUTH)
    ).status_code == 404


def test_working_copy_comparison_rule():
    sections = [
        Section(
            key="method", sentences=[Sentence(text="첫 문장임."), Sentence(text="둘째 문장임.")]
        ),
        Section(key="objective", sentences=[Sentence(text="목적 문장임.")]),
    ]
    same = [{"section": "method", "texts": ["첫 문장임.", "둘째 문장임."]}]
    assert working_changes_nothing(sections, same)
    assert working_changes_nothing(sections, [])  # 섹션이 없으면 바뀐 것도 없다
    assert working_changes_nothing(sections, [{"key": "method", "text": "첫 문장임. 둘째 문장임."}])
    assert working_changes_nothing(
        sections, [{"section": "method", "texts": ["첫 문장임. ", " 둘째 문장임"]}]
    )
    assert not working_changes_nothing(sections, [{"section": "method", "texts": ["첫 문장임."]}])
    assert not working_changes_nothing(
        sections, [{"section": "method", "texts": ["둘째 문장임.", "첫 문장임."]}]
    )
    assert not working_changes_nothing(sections, [{"section": "nope", "texts": []}])
    assert not working_changes_nothing(sections, ["method"])  # 모르는 모양은 편집으로 본다


async def _saved_texts(c, rid) -> dict[str, list[str]]:
    draft = (await c.get(f"/v1/runs/{rid}/draft", headers=AUTH)).json()
    return {s["key"]: [x["text"] for x in s["sentences"]] for s in draft["sections"]}


def _whole(draft: dict, **changed: list[str]) -> list[dict]:
    """④ 의 임시 저장 — 고치지 않은 칸까지 모든 칸의 글을 싣는다"""
    return [
        {
            "section": sec["key"],
            "texts": changed.get(sec["key"], [s["text"] for s in sec["sentences"]]),
        }
        for sec in draft["sections"]
    ]


async def test_an_old_screen_that_sends_blank_text_beside_the_sentences_loses_nothing(client):
    """⑤ [저장하고 검토 요청]이 `text: ""` 를 함께 보내 모든 칸이 빈 글로 저장됐다 (2026-12-30).
    고치기 전에 열어 둔 화면은 계속 그렇게 보내므로 서버도 지킨다."""
    rid, draft = await _drafted(client)
    before = await _saved_texts(client, rid)
    assert sum(1 for v in before.values() if v) > 2
    sections = _whole(draft, method=["고친 방법 문장."])
    body = {
        "sections": [{**s, "text": "", "order": None} for s in sections],
        "note": "임시 편집 저장",
        "base_version": 1,
    }
    r = await client.post(f"/v1/runs/{rid}/versions", json=body, headers=AUTH)
    assert r.status_code == 200, r.text
    assert await _saved_texts(client, rid) == {**before, "method": ["고친 방법 문장."]}


async def test_one_section_can_be_emptied_but_not_the_whole_proposal(client):
    rid, draft = await _drafted(client)
    before = await _saved_texts(client, rid)
    nothing = {"sections": [{"section": k, "text": ""} for k in before], "base_version": 1}
    r = await client.post(f"/v1/runs/{rid}/versions", json=nothing, headers=AUTH)
    assert r.status_code == 409 and "모든 칸" in r.json()["detail"]
    assert await _saved_texts(client, rid) == before
    one = {"sections": [{"section": "method", "texts": [], "text": ""}], "base_version": 1}
    r = await client.post(f"/v1/runs/{rid}/versions", json=one, headers=AUTH)
    assert r.status_code == 200, r.text
    assert await _saved_texts(client, rid) == {**before, "method": []}
