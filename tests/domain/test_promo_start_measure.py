"""시작 단계 문장 기준 측정 (ADR 0106 덧붙임, 2026-12-21 소유자 지시) — 지어낸 연구계획서 셋
(`tests/fixtures/promo/start_plans.json`, 분야·문체가 다름). 가짜 AI 가 계획서 문장을 그대로 옮겨
쓴다고
보고 `start_problem` 이 버리는 문장 수를 계획서별로 잰다.

완화 전(원문 대조 없음)에는 둘이 절반을 넘었다 → 계획서 원문에 그대로 있는 배경 문장("~하고 있다"·
"~한 실정이다")은 남기게 완화했다. 결과·성과 표현은 원문에 있어도 버린다. 이 표는 규칙이 바뀌면
깨진다 — 바꿀 때 측정 표를 다시 적을 것.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rra.domain.rules import promo_stages as S

PLANS = json.loads(
    (Path(__file__).parents[1] / "fixtures" / "promo" / "start_plans.json").read_text("utf-8")
)["plans"]

# (계획서, 문장 수, 완화 전 버림, 완화 뒤 버림)
MEASURED = [
    ("선로 배수 영상 판독(기술, 서술체)", 9, 6, 3),
    ("역사 냉방 에너지 관리(경영, 개조식)", 10, 7, 3),
    ("차량 정비 기록 활용(정책, 경어체)", 8, 4, 2),
]


def sentences(values: dict) -> list[str]:
    """기간 칸을 뺀 문단·연도별 목표 칸 — AI 가 옮겨 쓸 만한 계획서 문장."""
    out: list[str] = []
    for key, value in values.items():
        if key == "period" or not isinstance(value, list):
            continue
        for v in value:
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, dict) and v.get("goal"):
                out.append(v["goal"])
    return out


@pytest.mark.parametrize(("name", "total", "before", "after"), MEASURED)
def test_start_drop_ratio_before_and_after_relaxing(name, total, before, after):
    plan = next(p for p in PLANS if p["name"] == name)
    sents = sentences(plan["values"])
    source = S.source_sentences(sents)
    dropped_before = [s for s in sents if S.start_problem(s, short=False)]
    dropped_after = [s for s in sents if S.start_problem(s, short=False, source=source)]
    assert (len(sents), len(dropped_before), len(dropped_after)) == (total, before, after)
    assert len(dropped_after) * 2 <= total  # 완화 뒤에는 절반 이하


def test_any_plan_was_over_half_before_relaxing():
    over = [b * 2 > t for _, t, b, _ in MEASURED]
    assert sum(over) >= 2  # 완화한 이유 — 셋 가운데 둘이 절반을 넘었다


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
    assert (
        S.start_problem(
            "배수로 점검은 사람이  영상을 하나씩 보는 방식으로 이루어지고 있다",
            short=False,
            source=source,
        )
        is None
    )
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
