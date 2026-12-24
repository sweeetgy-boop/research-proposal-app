"""산출내역의 AI 품목·산출근거 제안 REST (ADR 0119) — 가짜 모드. 저장하지 않음, 거르기, 권한,
공용 계정 상한에 세기, 취소, AI 실패, 프롬프트에 들어가지 않는 것. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import asyncio
import json
import re
from unittest import mock

import pytest

from rra.application.ports.run_store import RunNotFound
from rra.application.usecases.argon_first import ArgonFirst
from rra.domain.rules import budget_suggest as rules
from rra.domain.rules import guest_cap
from rra.entrypoints.api import cancellable
from tests.entrypoints.test_budget_api import app_with, open_budget, save
from tests.entrypoints.test_projects_api import client_for, guest, new_run, staff


@pytest.fixture
async def app(tmp_path):
    return app_with(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


class SpyLLM:
    def __init__(self, answer='{"items": []}', error=None, delay=0.0):
        self.answer, self.error, self.delay = answer, error, delay
        self.prompts: list[str] = []

    async def complete(self, prompt, **_):
        self.prompts.append(prompt)
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.answer


def use(app, llm) -> SpyLLM:
    app.state.api_context.services["budget"].suggester.ask = ArgonFirst(None, llm)
    return llm


async def suggest(c, h, doc_id, **body):
    return await c.post(f"/v1/budget/{doc_id}/ai/suggest", headers=h, json=body)


async def test_suggestions_are_filtered_and_nothing_is_saved(client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    before = (await client.get(f"/v1/docs/{doc['doc_id']}", headers=h)).json()
    r = await suggest(client, h, doc["doc_id"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["failed"] is False and out["notice"] == ""
    got = [(s["category"], s["name"]) for s in out["suggestions"]]
    assert got == [
        ("direct_equipment", "계측용 센서"),
        ("direct_equipment", "자료 저장 장치"),
        ("domestic_travel", "연구활동비(국내여비)"),
        ("conference", "연구활동비(학회참가비)"),
        ("advisory", "연구활동비(외부전문가자문)"),
        ("commissioned", "현장 적용성 시험"),
        ("indirect", "연구 소개 자료"),
    ]
    assert out["dropped"] == {
        "numbers": 4,
        "category": 2,
        "invented": 1,
        "evidence": 1,
        "duplicate": 1,
    }
    assert out["dropped_notices"][0] == "숫자가 들어 있어 뺀 제안 4건"
    for s in out["suggestions"]:
        assert set(s) == {"id", "category", "category_name", "name", "basis", "evidence"}
        assert not rules.number_kind(s["name"]) and not rules.number_kind(s["basis"])
        assert s["evidence"][0]["title"]
    assert "9900" not in r.text
    # 문서는 그대로다 — 버전도 내용도
    assert (await client.get(f"/v1/docs/{doc['doc_id']}", headers=h)).json() == before


async def test_rows_on_the_screen_are_not_suggested_again(client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    now = {"equipment": [{"item": "계측용 센서"}], "none": ["commissioned"]}
    out = (await suggest(client, h, doc["doc_id"], budget=now)).json()
    names = [s["name"] for s in out["suggestions"]]
    assert "계측용 센서" not in names and "현장 적용성 시험" not in names
    every = ["equipment", "activity", "commissioned", "indirect"]
    out = (await suggest(client, h, doc["doc_id"], budget={"none": every})).json()
    assert out["suggestions"] == [] and out["notice"] == rules.NO_TARGET
    assert (await suggest(client, h, doc["doc_id"], budget={"months": []})).status_code == 422
    assert (await suggest(client, h, doc["doc_id"], amount=3)).status_code == 422


async def test_prompt_has_only_the_proposal(app, client):
    """사람이 적은 산출내역·금액, 유사과제 문구(특이사항), 도움말·고시는 AI 로 가지 않는다."""
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    assert (await save(client, h, doc["doc_id"], 1, account="지어낸과목")).status_code == 200
    llm = use(app, SpyLLM())
    out = (await suggest(client, h, doc["doc_id"])).json()
    assert out["notice"] == rules.NONE_FOUND and out["suggestions"] == []
    (prompt,) = llm.prompts
    assert '<item key="method"' in prompt
    for word in ("진동 센서", "45,050", "45050", "지어낸과목", "overlap_review", "budget_amount"):
        assert word not in prompt, word
    desk = app.state.api_context.services["budget"]
    for text in (prompt, desk.suggester.system):
        for source in desk.settings.help.sources:
            assert source.title not in text and source.notice_no not in text
        for tip in desk.settings.help.tips:
            assert not any(ln.text in text for ln in tip.lines)


async def test_ai_failure_is_told_and_all_dropped_is_empty(app, client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    use(app, SpyLLM(error=RuntimeError("비밀 내용")))
    r = await suggest(client, h, doc["doc_id"])
    assert r.status_code == 200 and r.json()["failed"] is True
    assert "호출 실패" in r.json()["notice"] and "비밀" not in r.text
    llm = use(app, SpyLLM("JSON 이 아닌 글"))
    assert "응답 형식 오류" in (await suggest(client, h, doc["doc_id"])).json()["notice"]
    assert len(llm.prompts) == 2  # 교정 재요청 한 번
    only = {"category": "printing", "name": "", "basis": "세 부 인쇄", "evidence_keys": ["method"]}
    use(app, SpyLLM(json.dumps({"items": [only]}, ensure_ascii=False)))
    out = (await suggest(client, h, doc["doc_id"])).json()
    assert out["suggestions"] == [] and out["notice"] == rules.NONE_FOUND
    assert out["dropped"] == {"numbers": 1} and out["failed"] is False


async def test_leaving_cancels_the_call(app, client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    use(app, SpyLLM(delay=30))
    gone = mock.AsyncMock(return_value=True)
    with (
        mock.patch.object(cancellable, "POLL_SECONDS", 0.01),
        mock.patch("starlette.requests.Request.is_disconnected", gone),
    ):
        r = await asyncio.wait_for(suggest(client, h, doc["doc_id"]), 10)
    assert r.status_code == cancellable.CANCELLED_STATUS


async def test_access(app, client):
    path = "/v1/budget/d-abc/ai/suggest"
    assert guest_cap.counts("guest", "POST", path) and not guest_cap.is_plain_post(path)
    assert (await client.post(path, json={})).status_code in (401, 403)
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    async with client_for(app) as other:  # 공용 계정 — 남의 문서는 404, 자기 것은 된다
        g = await guest(other)
        assert (await suggest(other, g, doc["doc_id"])).status_code == 404
        mine = await open_budget(other, g, await new_run(other, g))
        assert (await suggest(other, g, mine["doc_id"])).json()["suggestions"]


async def test_proposal_without_a_draft_is_409(app, client):
    h = await staff(client)
    rid = await new_run(client, h)
    doc = await open_budget(client, h, rid)
    runs = app.state.api_context.runs
    state = runs.store.load_state(runs.find_owner(rid), rid)
    state.status = "failed"
    runs.store.save_state(state)
    r = await suggest(client, h, doc["doc_id"])
    assert r.status_code == 409 and "초안이 아직 없습니다" in r.json()["detail"]


async def test_missing_proposal_is_409_and_other_kinds_are_404(app, client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    gone = mock.AsyncMock(side_effect=RunNotFound("r"))
    suggester = app.state.api_context.services["budget"].suggester
    with mock.patch.object(suggester, "proposal_values", gone):
        r = await suggest(client, h, doc["doc_id"])
    assert r.status_code == 409 and "제안서를 찾을 수 없어" in r.json()["detail"]
    ctx = app.state.api_context
    other = ctx.projects.create_doc(
        ctx.runs.find_owner(doc["run_id"]),
        kind="slides",
        title="지어낸 자료",
        project_id=doc["project_id"],
        content={},
    )
    assert (await suggest(client, h, other.id)).status_code == 404


async def test_item_text_is_cut_to_the_configured_length(app, client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    suggester = app.state.api_context.services["budget"].suggester
    suggester.config = suggester.config.model_copy(update={"max_item_chars": 7})
    llm = use(app, SpyLLM())
    await suggest(client, h, doc["doc_id"])
    texts = re.findall(r'<item key="[^"]*" name="[^"]*">(.*?)</item>', llm.prompts[0], re.S)
    assert texts and all(0 < len(t) <= 7 for t in texts)


async def test_lone_surrogate_does_not_break_the_answer(app, client):
    h = await staff(client)
    doc = await open_budget(client, h, await new_run(client, h))
    raw = '{"items": [{"category": "printing", "name": "", "basis": "안내서 \\ud800 인쇄", '
    use(app, SpyLLM(raw + '"evidence_keys": ["method"]}]}'))
    r = await suggest(client, h, doc["doc_id"])
    assert r.status_code == 200 and r.json()["dropped"] == {"bad_shape": 1}


async def test_without_the_settings_there_is_no_route(tmp_path):
    app = app_with(tmp_path, change=lambda raw: raw.pop("suggest"))
    async with client_for(app) as c:
        h = await staff(c)
        doc = await open_budget(c, h, await new_run(c, h))
        assert (await suggest(c, h, doc["doc_id"])).status_code in (404, 405)
        config = (await c.get("/v1/budget/config", headers=h)).json()["config"]
        assert config["suggest"] is False and config["help"]
