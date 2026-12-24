"""유사과제 연구비 참고 REST (ADR 0118) — 가짜 모드 앱. 과제·금액은 `adapters/fake/budget_reference`
의 지어낸 것이다. 실제 AI·검색 없음."""

from __future__ import annotations

import asyncio
import json

import pytest

from rra.domain.rules import guest_cap
from tests.entrypoints.test_budget_api import app_with, open_budget, save
from tests.entrypoints.test_projects_api import AUTH, IDEA, client_for, guest, new_run, staff

PATH = "/v1/budget/{id}/ai/reference"


@pytest.fixture
async def app(tmp_path):
    return app_with(tmp_path)


@pytest.fixture
async def client(app):
    async with client_for(app) as c:
        yield c


async def find(c, h, doc_id):
    return await c.post(PATH.format(id=doc_id), headers=h)


async def test_staff_gets_a_range_and_it_is_stored(client):
    h = await staff(client)
    rid = await new_run(client, h)
    view = await open_budget(client, h, rid)
    assert view["reference"] is None  # 누르기 전에는 찾지 않는다
    r = await find(client, h, view["doc_id"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["found"] is True and out["message"] == ""
    assert (out["based_on"], out["budget"]["version"]) == (1, 2)
    ref = out["budget"]["reference"]
    assert ref["stats"] == {"count": 3, "min": 45_678, "max": 120_000, "median": 80_000}
    assert ref["headline"].startswith("유사 과제 3건의 연구비: 최소 45,678 ~ 최대 120,000천원")
    assert [i["amount_text"] for i in ref["items"]] == [
        "120,000천원",
        "80,000천원",
        "45,678천원",
        "연구비 값 확인 필요",
    ]
    assert [o["amount"] for o in ref["items"][0]["others"]] == [118_500]
    assert [o["year"] for o in ref["items"][1]["others"]] == [2023]
    assert "own:" not in r.text and "alio:" not in r.text  # 내부 번호 없음
    # 입력·본문 금액은 그대로
    assert out["budget"]["input"] == view["input"] and out["budget"]["body"] == view["body"]
    again = (await client.get(f"/v1/budget/{view['doc_id']}", headers=h)).json()["budget"]
    assert again["reference"] == ref
    # 저장해도 남는다
    r = await save(client, h, view["doc_id"], 2)
    assert r.status_code == 200 and r.json()["budget"]["reference"] == ref


async def test_guest_sees_no_internal_project(client):
    h = await guest(client)
    did = (await open_budget(client, h, await new_run(client, h)))["doc_id"]
    r = await find(client, h, did)
    ref = r.json()["budget"]["reference"]
    assert ref["stats"] is None and ref["headline"].startswith("참고할 과제가 3건보다 적어")
    for hidden in ("배수로 상태 조사", "노반 침하 측정 방법", "역사 누수 탐지"):
        assert hidden not in json.dumps(ref, ensure_ascii=False)
    raw = await client.get(f"/v1/docs/{did}", headers=h)
    assert "역사 누수 탐지" not in raw.text
    # 관리자가 공용 계정 문서에서 다시 찾아도 범위는 문서 주인 기준
    async with client_for(client._transport.app) as admin:
        r = await find(admin, AUTH, did)
        assert r.status_code == 200 and "역사 누수 탐지" not in r.text


async def test_it_counts_as_an_ai_call():
    assert guest_cap.is_ai_call("POST", PATH.format(id="d-aaaaaaaaaaaa"))
    assert guest_cap.counts("guest", "POST", PATH.format(id="d-aaaaaaaaaaaa"))


async def test_permissions(app, client):
    h = await staff(client)
    did = (await open_budget(client, h, await new_run(client, h)))["doc_id"]
    async with client_for(app) as other:
        assert (await other.post(PATH.format(id=did))).status_code == 401
        assert (await find(other, await staff(other, "E2E-0002"), did)).status_code == 404
    assert (await find(client, h, "d-zzzzzzzzzzzz")).status_code == 404
    r = await client.get(f"/v1/budget/{did}", headers=h)
    assert r.json()["budget"]["reference"] is None  # 아무도 찾지 못했다


async def test_reference_cannot_be_written_through_the_shared_or_feature_path(client):
    h = await staff(client)
    did = (await open_budget(client, h, await new_run(client, h)))["doc_id"]
    forged = {"found_at": "2027-01-01", "items": []}
    r = await client.put(
        f"/v1/docs/{did}", headers=h, json={"base_version": 1, "content": {"reference": forged}}
    )
    assert r.status_code == 200
    assert (
        "reference" not in (await client.get(f"/v1/docs/{did}", headers=h)).json()["doc"]["content"]
    )
    assert (await save(client, h, did, 1, reference=forged)).status_code == 422


async def test_engine_failure_is_explained_and_not_saved(client):
    h = await staff(client)
    idea = {**IDEA, "goal": "유사과제 확인 실패 시험"}
    r = await client.post("/v1/runs", headers=h, json=idea)
    did = (await open_budget(client, h, r.json()["run_id"]))["doc_id"]
    out = (await find(client, h, did)).json()
    assert out["found"] is False and "확인하지 못했습니다" in out["message"]
    assert out["budget"]["version"] == 1 and out["budget"]["reference"] is None


async def test_cancelled_request_saves_nothing(app, client, monkeypatch):
    h = await staff(client)
    did = (await open_budget(client, h, await new_run(client, h)))["doc_id"]
    started, stopped = asyncio.Event(), asyncio.Event()

    async def slow(req, principal):
        started.set()
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()

    monkeypatch.setattr(app.state.api_context.services["budget"].reference, "overlap", slow)
    from starlette.requests import Request

    async def gone(self):
        return started.is_set()

    monkeypatch.setattr(Request, "is_disconnected", gone)
    r = await find(client, h, did)
    assert r.status_code == 499 and stopped.is_set()
    view = (await client.get(f"/v1/budget/{did}", headers=h)).json()["budget"]
    assert view["version"] == 1 and view["reference"] is None


async def test_switch_off_is_404(tmp_path):
    async with client_for(app_with(tmp_path, budget_yaml="enabled: false\n")) as c:
        assert (await find(c, await staff(c), "d-aaaaaaaaaaaa")).status_code == 404
