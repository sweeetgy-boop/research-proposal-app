"""산출내역을 공유받은 사람이 보는 본문 (ADR 0115 덧붙임) — 가짜 모드 앱. 보기만·의견 쓰기, 비목에
단 의견이 새 버전 뒤에도 그 비목에 남는 것, 다른 과제 정보가 나가지 않는 것. 자료는
모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from tests.entrypoints.test_budget_api import BUDGET, app_with, open_budget, save
from tests.entrypoints.test_projects_api import client_for, new_run, staff

OTHER_NO = "E2E-0002"
HIDDEN = ("지어낸이름", "선로 점검 로봇", "budget_reference", "run_id", "body_basis", "비밀과목")


@pytest.fixture
def app(tmp_path):
    return app_with(tmp_path)


async def shared(a, ha, level: str) -> tuple[str, str, str]:
    """채우고 유사과제 참고까지 찾은 산출내역을 공유 → (제안서 번호, 문서 번호, 공유 번호)."""
    rid = await new_run(a, ha)
    did = (await open_budget(a, ha, rid))["doc_id"]
    r = await save(a, ha, did, 1, account="비밀과목")
    assert r.status_code == 200, r.text
    r = await a.post(f"/v1/budget/{did}/ai/reference", headers=ha)
    assert r.status_code == 200 and "선로 점검 로봇" in r.text
    body = {"doc_id": did, "staff_no": OTHER_NO, "level": level}
    r = await a.post("/v1/shares", headers=ha, json=body)
    assert r.status_code == 201, r.text
    return rid, did, r.json()["share"]["id"]


async def test_a_viewer_reads_amounts_items_and_basis(app):
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a), await staff(b, OTHER_NO)
        rid, did, _ = await shared(a, ha, "view")
        r = await b.get(f"/v1/shares/docs/{did}", headers=hb)
        assert r.status_code == 200, r.text
        view = r.json()
        assert view["role"] == "viewer" and view["can"]["comment"] is False
        text = {i["key"]: i["text"] for i in view["items"]}
        assert text["net_total"] == "45,050천원" and text["gross_total"] == "63,050천원"
        assert "내부인건비 (미지급): 18,000천원" in text["total_table"]
        assert text["detail_direct_equipment"] == (
            "1. 진동 센서 · 수량 3개 × 단가 1,250천원 · 금액 3,750천원\n합계 3,750천원"
        )
        assert "산출근거: 현장 조사 4회" in text["detail_direct_activity"]
        assert text["whole"] == "" and view["items"][-1]["key"] == "whole"
        for hidden in (*HIDDEN, rid):
            assert hidden not in r.text, hidden
        add = {"item_key": "detail_direct_equipment", "body": "단가를 확인해 주십시오."}
        r = await b.post(f"/v1/shares/docs/{did}/comments", headers=hb, json=add)
        assert r.status_code == 403


async def test_comments_stay_on_their_item_after_a_new_version(app):
    async with client_for(app) as a, client_for(app) as b:
        ha, hb = await staff(a), await staff(b, OTHER_NO)
        _, did, _ = await shared(a, ha, "comment")
        url = f"/v1/shares/docs/{did}/comments"
        for key, title in (
            ("detail_direct_equipment", "연구시설·장비·재료비"),
            ("total_table", "총괄표"),
            ("whole", "문서 전체"),  # 전부터 있던 자리
        ):
            r = await b.post(url, headers=hb, json={"item_key": key, "body": f"{title} 의견"})
            assert r.status_code == 201, r.text
            assert r.json()["comment"]["item_title"] == title
        r = await b.post(url, headers=hb, json={"item_key": "detail_none", "body": "x"})
        assert r.status_code == 422
        # 주인이 장비를 모두 지우고 여비 줄만 바꾼 새 버전 — 의견은 그 비목에 그대로
        version = (await a.get(f"/v1/budget/{did}", headers=ha)).json()["budget"]["version"]
        changed = {**BUDGET, "equipment": [], "months": "10"}
        assert (await save(a, ha, did, version, budget=changed)).status_code == 200
        rows = (await b.get(url, headers=hb)).json()["comments"]
        assert sorted((c["item_key"], c["item_title"]) for c in rows) == [
            ("detail_direct_equipment", "연구시설·장비·재료비"),
            ("total_table", "총괄표"),
            ("whole", "문서 전체"),
        ]
        items = (await b.get(f"/v1/shares/docs/{did}", headers=hb)).json()["items"]
        text = {i["key"]: i["text"] for i in items}
        assert text["months"] == "10개월" and text["detail_direct_equipment"] == ""


def test_without_the_budget_feature_there_is_no_budget_reader(tmp_path):
    app = app_with(tmp_path, budget_yaml="enabled: false\n")
    assert app.state.api_context.services["shares"].readers == {}
