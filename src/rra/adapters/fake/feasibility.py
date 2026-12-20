"""가짜 모드(RRA_FAKE_LLM)의 타당성 검토 AI — 결정적 답 (ADR 0094).

프롬프트의 `<item key="…">글</item>` 가운데 글이 있는 항목과 `<row id="S…">` 를 읽어, 그것만 근거로
가리키는 의견을 낸다(수치 없음 — 검증을 지난다). e2e·화면 시험용이다. `adapters/fake/__init__` 에
내보내지 않는다 — 조립 확장(`compose_ext/feasibility.py`)이 직접 import 한다.
"""

from __future__ import annotations

import json
import re

_ITEM = re.compile(r'<item key="([a-z_]+)" name="[^"]*">(.*?)</item>', re.S)
_ROW = re.compile(r'<row id="(S\d+)" 확인필요="(예|아니오)" 유사함="(예|아니오)"')


class FakeFeasibilityLLM:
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
        return json.dumps(answer(prompt), ensure_ascii=False)


def _first(filled: list[str], *keys: str) -> list[str]:
    for key in keys:
        if key in filled:
            return [key]
    return filled[:1]


def answer(prompt: str) -> dict:
    filled = [k for k, text in _ITEM.findall(prompt) if text.strip()]
    rows = _ROW.findall(prompt)
    flagged = [r for r, blocking, similar in rows if blocking == "예" or similar == "예"]
    need = _first(filled, "tech_importance", "policy_importance", "objective")
    method = _first(filled, "method")
    practical = _first(filled, "utilization", "utilization_methods")
    out: dict = {
        "necessity": [
            {
                "text": "제안서가 밝힌 현장 문제와 연구목적이 이어져 연구 추진의 필요성이 인정됨.",
                "basis": need,
                "rows": [],
            }
        ]
        if need
        else [],
        "rd_cost": [
            {
                "text": (
                    "소요예산은 연구 방법에 적힌 조사·시험 범위와 함께 "
                    "세부 산출 근거를 확인할 필요가 있음."
                ),
                "basis": ["budget_amount", *method],
                "rows": [],
            }
        ]
        if "budget_amount" in filled
        else [],
        "criteria": {
            "scope": {
                "verdict": "met" if need else "unknown",
                "reason": "연구목적과 연구내용의 범위가 제안 사유에 맞게 정해져 있음.",
                "basis": _first(filled, "objective", "method"),
            },
            "overlap": {
                "verdict": "partly" if flagged else "met",
                "reason": "유사과제 검색 결과의 확인 필요 과제와 대상·방법의 차이를 확인해야 함."
                if flagged
                else "유사과제 검색에서 확인이 필요한 과제가 없음.",
                "basis": [] if flagged or not need else need,
                "rows": flagged[:2],
            },
            "method": {
                "verdict": "partly" if method else "unknown",
                "reason": "연구 방법이 단계별로 적혀 있으나 검증 방법을 더 구체화할 필요가 있음.",
                "basis": method,
            },
            "practical": {
                "verdict": "met" if practical else "not_met",
                "reason": "연구결과 활용계획에 현장 적용 방안이 적혀 있음."
                if practical
                else "연구결과 활용계획이 비어 있어 실용화 추진 여부를 판단하기 어려움.",
                "basis": practical or need,
            },
        },
        "grade": {
            "value": "B" if need else None,
            "reason": (
                "연구 필요성은 인정되나 중복 여부와 연구 방법을 세부적으로 검토할 필요가 있음."
            ),
            "basis": need + method,
            "rows": flagged[:1],
        },
        "advice": [
            {
                "text": "유사과제와 다른 점을 연구 방법 항목에 한 문장으로 밝히면 좋음.",
                "basis": method or need,
                "rows": flagged[:1],
            }
        ]
        if method or need
        else [],
    }
    return out
