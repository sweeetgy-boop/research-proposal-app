"""시작 단계 문장 기준 측정 (ADR 0106 덧붙임, 2026-12-21 소유자 지시) — 지어낸 연구계획서 셋
(`tests/fixtures/promo/start_plans.json`, 분야·문체가 다름). 가짜 AI 가 계획서 문장을 그대로 옮겨
쓴다고
보고 `start_problem` 이 버리는 문장 수를 계획서별로 잰다.

완화 전(원문 대조 없음)에는 둘이 절반을 넘었다 → 1차: 계획서 원문에 그대로 있는 배경 문장("~하고
있다"·
"~한 실정이다")은 남긴다. 2차(소유자 결정): 목표·연구내용 칸 원문의 "~을
개발한다/구축한다/수행한다",
필요성 칸 원문의 "~이 필요하다/필요합니다"도 남긴다 — 칸이 다르면 남기지 않는다. 결과·성과 표현은
원문에 있어도 버린다. 이 표는 규칙이 바뀌면 깨진다 — 바꿀 때 측정 표를 다시 적을 것.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from rra.domain.models.form import FormSpec
from rra.domain.rules import promo_stages as S

PLANS = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "promo" / "start_plans.json").read_text("utf-8")
)["plans"]
FORMS = Path(__file__).parents[2] / "config" / "forms"

# (계획서, 문장 수, 완화 전 버림, 1차 완화(배경 "~하고 있다") 뒤, 2차 완화(목표·내용 칸 "~을
# 개발한다"·
#  필요성 칸 "~이 필요하다") 뒤)
MEASURED = [
    ("선로 배수 영상 판독(기술, 서술체)", 9, 6, 3, 2),
    ("역사 냉방 에너지 관리(경영, 개조식)", 10, 7, 3, 3),
    ("차량 정비 기록 활용(정책, 경어체)", 8, 4, 2, 1),
]


@pytest.fixture(scope="module")
def plan_spec() -> FormSpec:
    return FormSpec.model_validate(
        yaml.safe_load((FORMS / "bylaw_annex03.yaml").read_text("utf-8"))
    )


def plan_items(spec: FormSpec, values: dict) -> list[S.MaterialItem]:
    return S.material_items("research_plan", spec, values)


def sentences(items: list[S.MaterialItem]) -> list[str]:
    """기간 칸을 뺀 칸의 원문 줄 — AI 가 옮겨 쓸 만한 계획서 문장."""
    return [line for i in items if i.key != "period" for line in i.lines]


@pytest.mark.parametrize(("name", "total", "before", "first", "second"), MEASURED)
def test_start_drop_counts_before_and_after_relaxing(plan_spec, name, total, before, first, second):
    plan = next(p for p in PLANS if p["name"] == name)
    items = plan_items(plan_spec, plan["values"])
    sents = sentences(items)
    source = S.start_source(items)
    dropped = [
        [s for s in sents if S.start_problem(s, short=False, **kw)]
        for kw in ({}, {"source": source.all}, {"source": source})
    ]
    assert (len(sents), *(len(d) for d in dropped)) == (total, before, first, second)
    assert len(dropped[2]) * 2 <= total  # 완화 뒤에는 절반 이하


def test_any_plan_was_over_half_before_relaxing():
    over = [b * 2 > t for _, t, b, _, _ in MEASURED]
    assert sum(over) >= 2  # 1차 완화한 이유 — 셋 가운데 둘이 절반을 넘었다


def test_relaxing_keeps_only_background_sentences_found_in_the_plan():
    plan = [
        "배수로 점검은 사람이 영상을 하나씩 보는 방식으로 이루어지고 있다.",
        "같은 고장이 되풀이되는 실정입니다.",
    ]
    source = S.source_sentences(plan)
    for text in plan:
        assert S.start_problem(text, short=False, source=source) is None
        assert S.start_problem(text, short=False) == S.DROP_NOT_PLAN  # 원문 대조 없이는 버림
    # 띄어쓰기·끝 마침표만 달라도 같은 문장
    spaced = "배수로 점검은 사람이  영상을 하나씩 보는 방식으로 이루어지고 있다"
    assert S.start_problem(spaced, short=False, source=source) is None
    # 원문에 없는 배경 문장, 배경 꼴이 아닌 원문 문장은 그대로 버림
    assert (
        S.start_problem("점검 인력이 부족하고 있다.", short=False, source=source) == S.DROP_NOT_PLAN
    )
    other = S.source_sentences(["영상으로 배수로 막힘을 가르는 기준이 아직 없다."])
    assert S.start_problem(
        "영상으로 배수로 막힘을 가르는 기준이 아직 없다.", short=False, source=other
    ) == (S.DROP_NOT_PLAN)
    # 결과·성과 표현은 원문에 있어도 버림
    done = ["노반 보수 비용이 크게 줄었고 민원도 이어지고 있다.", "연구 성과가 쌓이고 있다."]
    done_source = S.source_sentences(done)
    for text in done:
        assert S.start_problem(text, short=False, source=done_source) == S.DROP_RESULT


# ── 2차 완화: 칸 × 꼴 × 원문 있음/없음 ─────────────────────────
DEVELOP = "선로 배수로 막힘을 영상으로 판독하는 기술을 개발한다."
BUILD = "역사별 냉방 전력 관리 체계를 구축합니다."
PERFORM = "시범 역사 세 곳에서 현장 시험을 수행한다."
NEED = "정비 기록을 모아 고장 원인을 찾는 방법이 필요합니다."
NEED2 = "배수로 막힘을 가르는 기준이 필요하다."
DID = "판독 기술을 개발했다."
ACHIEVED = "판독 정확도 90%를 달성했다."


def _item(source: str, key: str, *lines: str) -> S.MaterialItem:
    return S.MaterialItem(
        source=source, title=key, role="goal", text=" ".join(lines), lines=lines, key=key
    )


@pytest.mark.parametrize(
    ("source", "key", "text", "in_source", "want"),
    [
        # 계획서 목표·연구내용 칸 — 원문 그대로면 남김
        ("research_plan", "final_goal", DEVELOP, True, None),
        ("research_plan", "final_goal", BUILD, True, None),
        ("research_plan", "yearly_goals", PERFORM, True, None),
        ("research_plan", "final_goal", DEVELOP, False, S.DROP_NOT_PLAN),  # 원문에 없음
        # 계획서 필요성 칸
        ("research_plan", "importance_technical", NEED, True, None),
        ("research_plan", "importance_economic", NEED2, True, None),
        ("research_plan", "importance_other", NEED, False, S.DROP_NOT_PLAN),
        # 칸이 다르면 남기지 않음
        ("research_plan", "effect_technical", DEVELOP, True, S.DROP_NOT_PLAN),
        (
            "research_plan",
            "importance_technical",
            DEVELOP,
            True,
            S.DROP_NOT_PLAN,
        ),  # 필요성 칸의 개발한다
        ("research_plan", "final_goal", NEED, True, S.DROP_NOT_PLAN),  # 목표 칸의 필요하다
        ("research_plan", "effect_other", NEED, True, S.DROP_NOT_PLAN),
        # 제안서의 대응 칸
        ("proposal", "objective", DEVELOP, True, None),
        ("proposal", "method", PERFORM, True, None),
        ("proposal", "tech_importance", NEED, True, None),
        ("proposal", "policy_importance", NEED2, True, None),
        ("proposal", "expected_technology", DEVELOP, True, S.DROP_NOT_PLAN),
        ("proposal", "utilization", NEED, True, S.DROP_NOT_PLAN),
        # 결과 표현은 원문 목표 칸에 있어도 버림
        ("research_plan", "final_goal", DID, True, S.DROP_RESULT),
        ("research_plan", "final_goal", ACHIEVED, True, S.DROP_RESULT),
        ("proposal", "objective", DID, True, S.DROP_RESULT),
    ],
)
def test_goal_content_and_need_sentences_by_field(source, key, text, in_source, want):
    lines = (text,) if in_source else ("다른 문장이다.",)
    src = S.start_source([_item(source, key, *lines)])
    assert S.start_problem(text, short=False, source=src) == want


def test_spacing_only_difference_still_matches_and_method_fields_drop_under_caution():
    item = S.MaterialItem(
        source="proposal",
        title="연구 방법",
        role="method",
        text=PERFORM,
        lines=(PERFORM,),
        key="method",
    )
    spaced = "시범 역사 세 곳에서  현장 시험을 수행한다"
    assert S.start_problem(spaced, short=False, source=S.start_source([item])) is None
    # 특허 출원 전 주의면 방법 칸은 AI 에게도 주지 않으므로 원문 대조에서도 뺀다
    cautious = S.start_source([item], caution=True)
    assert S.start_problem(PERFORM, short=False, source=cautious) == S.DROP_NOT_PLAN
