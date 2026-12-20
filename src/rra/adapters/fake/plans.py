"""가짜 모드(RRA_FAKE_LLM)의 연구계획서 AI — 결정적 답 (ADR 0095).

프롬프트의 `<item key="…">글</item>`(글이 있는 항목)·`<target key="…"/>`·`<years n="…"/>`·
`<eval …/>` 를 읽어, 글이 있는 항목만 근거로 가리키는 답을 낸다. 수치는 제안서 글에 있는 것만 옮긴다
(연도별 목표 1차년도는 연구목적 문장 가운데 숫자가 든 것을 그대로, 나머지 연도는 수치 없는 목표 —
앱이 빈칸 + 안내로 바꾸는지 보이게). e2e·화면 시험용이다. `adapters/fake/__init__` 에 내보내지
않는다 — 조립 확장(`compose_ext/plans.py`)이 직접 import 한다.
"""

from __future__ import annotations

import json
import re

_ITEM = re.compile(r'<item key="([a-z_0-9]+)" name="([^"]*)">(.*?)</item>', re.S)
_TARGET = re.compile(r'<target key="([a-z_0-9]+)" name="([^"]*)"/>')
_YEARS = re.compile(r'<years n="(\d+)"/>')
_EVAL = re.compile(r'<eval key="([a-z_0-9]+)" name="[^"]*" points="(\d+)" items="([^"]*)"/>')
_DIGIT = re.compile(r"\d")

DRAFT_SOURCES = {
    "importance_economic": ("expected_management", "objective"),
    "importance_technical": ("tech_importance", "method"),
    "importance_other": ("strategy_alignment", "policy_importance", "objective"),
    "differentiation": ("overlap_review", "method"),
    "final_goal": ("objective",),
    "cooperation": ("method",),
    "effect_economic": ("expected_management",),
    "effect_technical": ("expected_technology",),
    "effect_other": ("expected_standing",),
    "utilization_plan": ("utilization",),
    "dissemination": ("expected_standing", "utilization"),
}


class FakePlansLLM:
    """LLMPort — `complete(prompt, system=…, max_tokens=…, json_mode=…)`."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        prompt: str,
        *,
        system: str = "",
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> str:
        self.calls += 1
        if "<eval " in prompt:
            return json.dumps(self_eval_answer(prompt), ensure_ascii=False)
        return json.dumps(draft_answer(prompt), ensure_ascii=False)


def _filled(prompt: str) -> dict[str, tuple[str, str]]:
    return {k: (name, text.strip()) for k, name, text in _ITEM.findall(prompt) if text.strip()}


def draft_answer(prompt: str) -> dict:
    filled = _filled(prompt)
    items: dict[str, list] = {}
    for key, name in _TARGET.findall(prompt):
        source = next((s for s in DRAFT_SOURCES.get(key, ()) if s in filled), None)
        if source is None:
            items[key] = []
            continue
        label = re.sub(r"^\(\d+\)\s*", "", name)  # "(1) 경제적인 측면" — 번호는 옮기지 않는다
        items[key] = [
            {
                "text": f"제안서의 {filled[source][0]} 내용을 바탕으로 {label} 항목을 구체화함.",
                "basis": [source],
            }
        ]
    match = _YEARS.search(prompt)
    years = int(match.group(1)) if match else 1
    objective = filled.get("objective", ("", ""))[1].splitlines()
    numbered = next((ln for ln in objective if _DIGIT.search(ln)), "")
    method = "method" if "method" in filled else None
    goals = []
    for i in range(years):
        row: dict = {}
        if i == 0 and numbered:
            row["goal"] = {"text": numbered, "basis": ["objective"]}
        elif "objective" in filled:
            row["goal"] = {"text": "현장 적용 범위를 넓혀 목표를 달성함", "basis": ["objective"]}
        if method:
            row["content"] = {"text": "연구 방법에 적힌 단계를 차례로 수행함", "basis": [method]}
        goals.append(row)
    return {"items": items, "yearly_goals": goals}


def self_eval_answer(prompt: str) -> dict:
    filled = _filled(prompt)
    budget_known = "총계: 빈칸" not in prompt and "총계:" in prompt
    out: dict = {}
    for key, points, related in _EVAL.findall(prompt):
        keys = [k for k in related.split(",") if k]
        basis = [k for k in keys if k in filled]
        if key == "budget" and budget_known:
            basis = keys[:1]
        if not basis:
            continue
        out[key] = {
            "score": min(int(points), 7),
            "reason": "연구계획서의 해당 항목이 작성되어 있음.",
            "basis": basis[:1],
            "advice": [{"text": "항목의 내용을 더 구체적으로 적으면 좋음.", "basis": basis[:1]}],
        }
    return {"items": out}
