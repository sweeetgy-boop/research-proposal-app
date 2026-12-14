"""추천 과제안 사전 판정 (ADR 0076) — 과제안을 보여 주기 전에, 그 안을 고른 뒤의 입력으로 생성
게이트와 같은 판정을 돌려 확인이 필요한 과제를 카드에 싣는다("기존 ○○ 과제와 일부 겹침").

2026-12-14 운영: 추천 과제안을 고른 뒤 ③ 에서 생성이 막혔다 — 앱이 추천한 안을 스스로 막는 모순.
"""

from __future__ import annotations

import httpx

from rra.domain.models import ProjectRecommendation, ProposalRequest
from rra.domain.rules.recommendation import all_overlap_text, card_request
from tests.entrypoints.test_api import AUTH, SLOTS, build
from tests.entrypoints.test_recommend_api import FakeRecommend
from tests.entrypoints.ui.fake_app import make_assistant


def _client(*, blocking: bool):
    app, _ = build(make_assistant(blocking=blocking), recommend=FakeRecommend())
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000"
    )


async def _cards(c) -> list[dict]:
    r = await c.post("/v1/precheck/recommendations", json=SLOTS, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()["recommendations"]["recommendations"]


async def test_cards_that_would_be_stopped_at_generation_carry_the_overlapping_titles():
    async with _client(blocking=True) as c:
        cards = await _cards(c)
        assert cards and all(card["gate_titles"] for card in cards)
        assert all(len(card["gate_titles"]) <= 2 for card in cards)
        # 고른 뒤의 입력으로 생성 요청을 하면 실제로 막힌다 — 표시와 판정이 같다
        picked = {
            **SLOTS,
            "title_hint": cards[0]["title"],
            "goal": cards[0]["goal"] or SLOTS["goal"],
        }
        r = await c.post("/v1/runs", json=picked, headers=AUTH)
        assert r.status_code == 409 and r.json()["code"] == "overlap_unconfirmed"


async def test_cards_without_overlap_have_no_mark():
    async with _client(blocking=False) as c:
        cards = await _cards(c)
        assert cards and all(card["gate_titles"] == [] for card in cards)


def test_card_request_matches_what_the_screen_sends_after_picking():
    req = ProposalRequest(
        current_state="현황",
        root_cause="원인",
        limitation="한계",
        goal="원래 목표",
        title_hint="가제",
    )
    rec = ProjectRecommendation(
        title="새 과제명",
        summary="요약",
        differentiation="차별점",
        goal="",
        method="방법",
        scope="",
    )
    out = card_request(req, rec)
    assert (out.title_hint, out.goal, out.method, out.scope, out.differentiation) == (
        "새 과제명",
        "원래 목표",  # 카드에 목표가 없으면 원래 목표 그대로 (웹 cardFields 와 같다)
        "방법",
        "",
        "차별점",
    )
    assert out.current_state == "현황" and out.search_text() != req.search_text()
    with_goal = card_request(req, rec.model_copy(update={"goal": "카드 목표"}))
    assert with_goal.goal == "카드 목표"


def test_all_overlap_text_says_no_plan_to_recommend():
    assert (
        all_overlap_text(2)
        == "추천할 과제 없음 — 만든 과제안 2건이 모두 기존 과제와 겹쳐 뺐습니다."
    )
