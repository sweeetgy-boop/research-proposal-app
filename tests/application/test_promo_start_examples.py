"""시작 홍보문 예시 (2026-12-21 소유자 지시) — 지어낸 계획서
셋(`tests/fixtures/promo/start_plans.json`)을
시험 대역 `CopyPlanLLM`(계획서 칸 문장을 그대로 옮겨 씀)으로 보도자료를 만들고, 규칙을 거친 최종
글에
과제의 **목표**와 **필요성**이 들어갔는지 본다(비율이 아니라 내용). 예시 전문은 보고서에 붙인다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rra.domain.rules import promo as rules
from tests.application.test_promo_stages_usecase import OWNER, PID, add, make
from tests.fakes_promo import CopyPlanLLM

PLANS = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "promo" / "start_plans.json").read_text("utf-8")
)["plans"]
GOAL_KEYS = ("final_goal", "yearly_goals")
NEED_KEYS = ("importance_economic", "importance_technical", "importance_other")


def _texts(values: dict, keys: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for key in keys:
        for v in values.get(key, []):
            out.append(v["goal"] if isinstance(v, dict) else v)
    return out


async def press_for(plan: dict):
    desk, projects = make(CopyPlanLLM())
    add(projects, "research_plan", "지어낸 계획서", {"values": plan["values"]}, "bylaw_annex03")
    doc = await desk.create(OWNER, stage="start", kinds=["press"], project_id=PID)
    return rules.read_content(doc.content)


@pytest.mark.parametrize("plan", PLANS, ids=[p["name"] for p in PLANS])
async def test_start_press_keeps_the_goal_and_the_need(plan):
    content = await press_for(plan)
    body = content.press.body
    goals = [t for t in _texts(plan["values"], GOAL_KEYS) if t in body]
    needs = [t for t in _texts(plan["values"], NEED_KEYS) if t in body]
    assert goals, f"목표가 빠졌다: {body}"
    assert needs, f"필요성이 빠졌다: {body}"
    assert all("했다" not in b and "했습니다" not in b for b in body)
