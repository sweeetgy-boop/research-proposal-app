"""연구계획서가 다른 기능에서 읽는 연구개발비 (ADR 0117).

기능끼리 서로 import 하지 않는다 — 연구계획서(`usecases/plans`)는 이 Protocol 만 알고, 조립
(`compose_ext/plans`)이 예상 연구비(안) 기능의 읽기 도우미(`compose_ext/_budget`)를 넘긴다. 그
기능이 꺼져 있으면 넘기지 않는다(None — 종전대로 빈 연구개발비).
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class PlanBudgetPort(Protocol):
    def budget_for_plan(self, owner: str, run_id: str) -> dict[str, Any] | None:
        """그 제안서의 산출내역을 연구계획서 입력(`BudgetInput`) 꼴로 — 산식으로 낸 줄 금액은 금액
        칸에 적혀 있다. 산출내역이 없거나 잠겼거나 채운 내용이 없으면 None. 부르는 쪽은 예외도
        "옮기지 못했다"로 다룬다(이어 쓰기를 막지 않는다)."""
        ...
