"""RefinedProposalRendererPort 구현 — 다듬은 제안서 항목 값 → 별지 제2호서식 HWPX (ADR 0099).

기존 제안서 렌더러(`HwpxRenderer`)를 **그대로** 쓴다. 작업 문서 값(별지 제2호 항목 key)을 렌더러가
받는 모양으로 바꾸기만 한다:
- 여러 문장 칸·연구과제명 → 초안 섹션(`Section`, 문장 = 줄). 섹션 key 는 서식 항목 key 와 같다.
- 과제유형·활용계획 선택 → 확정 선택(`Confirmation`). 확정이 없어도 거부하지 않는다(빈 괄호 그대로).
- 전략방향·전략과제 → 렌더러의 `extra`(올린 파일의 글 그대로 — 전략체계 목록 id 가 아니다).
- 예산과목·금액·제안부서 → 렌더러 입력 칸(예산 금액은 천원 단위 숫자만 읽는다, 숫자가 아니면 글
  그대로).
- 개인정보·날인 → 넣지 않는다(빈칸). 제안일자 → 템플릿 모드는 양식의 빈칸 그대로, 생성 모드도 빈칸
  (렌더러의 생성 모드는 렌더 날짜를 넣으므로 빈 글로 덮는다).
보안 F(sanitize → escape → defusedxml 재파싱)는 렌더러가 한다. 이 모듈은 파일을 쓰지 않는다.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from typing import Any

from rra.adapters.rendering.hwpx import HwpxRenderer
from rra.domain.models import Confirmation, Draft, Section, Sentence
from rra.domain.models.request import SHORT_MAX, Budget, ProposalRequest

# 렌더러 섹션(=서식 항목 key) — slots.yaml text 의 칸
SECTION_KEYS: tuple[str, ...] = (
    "title",
    "policy_importance",
    "tech_importance",
    "strategy_alignment",
    "objective",
    "method",
    "expected_management",
    "expected_technology",
    "expected_standing",
    "utilization",
    "overlap_review",
)
CHOICES: dict[str, str] = {"task_type": "task_type", "utilization_methods": "utilization"}
_AMOUNT = re.compile(r"^\s*\d{1,3}(?:,\d{3})*\s*$|^\s*\d+\s*$")
SHORT = SHORT_MAX  # ProposalRequest 의 짧은 칸 상한 (예산과목·제안부서) — 넘으면 extra 로 그대로


def _lines(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list | tuple):
        return [str(v) for v in value if isinstance(v, str) and v.strip()]
    return []


def _text(value: Any) -> str:
    return " ".join(_lines(value)).strip()


class RefinedProposalRenderer:
    """`base` = 제안서 렌더러(`composition.build_renderer`). 선택 칸 확정을 요구하지 않는 사본을
    쓴다."""

    def __init__(self, base: HwpxRenderer):
        self.base = copy.copy(base)
        self.base.required_choices = ()

    def __repr__(self) -> str:
        return f"RefinedProposalRenderer(mode={self.mode})"

    @property
    def mode(self) -> str:
        return self.base.mode

    def _extra_ph(self, path: str) -> str | None:
        slots = self.base.slots
        return slots.input.get(path) or slots.render_only.get(path)

    def render(self, values: Mapping[str, Any]) -> bytes:
        sections = [
            Section(
                key=k, sentences=[Sentence(text=t, origin="input") for t in _lines(values.get(k))]
            )
            for k in SECTION_KEYS
            if _lines(values.get(k))
        ]
        extra: dict[str, str] = {}
        account = _text(values.get("budget_account"))
        amount = _text(values.get("budget_amount"))
        department = _text(values.get("department"))
        number = int(amount.replace(",", "")) if amount and _AMOUNT.match(amount) else None
        budget = Budget(
            account=account if len(account) <= SHORT else "", amount_thousand_krw=number
        )
        if account and len(account) > SHORT and (ph := self._extra_ph("budget.account")):
            extra[ph] = account
        if amount and number is None and (ph := self._extra_ph("budget.amount_thousand_krw")):
            extra[ph] = amount
        if department and len(department) > SHORT and (ph := self._extra_ph("department")):
            extra[ph] = department
        strategy = self.base.slots.choice.get("strategy_alignment", {})
        for key, slot in (("strategy_direction", "direction"), ("strategy_task", "task")):
            text = _text(values.get(key))
            if text and slot in strategy:
                extra[strategy[slot]] = text
        if self.mode != "template" and (ph := self._extra_ph("proposed_on")):
            extra[ph] = ""  # 생성 모드는 렌더 날짜를 넣는다 — 제안일자는 비워 둔다
        # 제안 입력은 쓰지 않는다(올린 문서에는 없다) — 렌더러가 읽는 칸만 둔 빈 입력
        request = ProposalRequest.model_construct(
            current_state="",
            root_cause="",
            limitation="",
            goal="",
            remarks="",
            department=department if len(department) <= SHORT else "",
            budget=budget if (budget.account or number is not None) else None,
        )
        draft = Draft(run_id="refine", request=request, sections=sections)
        picked = {
            target: [v for v in values.get(key) or [] if isinstance(v, str)]
            for key, target in CHOICES.items()
        }
        confirmation = Confirmation(choices={k: v for k, v in picked.items() if v})
        return self.base.render(draft, confirmation=confirmation, proposer=None, extra=extra)
