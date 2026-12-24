"""예상 연구비(안)을 읽는 조립 공용 도우미 (ADR 0117) — 밑줄 모듈이라 기능으로 세지 않는다.

budget = plan_budget(parts)      # PlanBudgetPort 또는 None(기능이 꺼져 있다)
"""

from __future__ import annotations

from typing import Any


def plan_budget(parts: Any) -> Any:
    """연구계획서로 넘길 산출내역을 읽는 쪽. 스위치는 `config/budget.yaml enabled` 그대로 본다."""
    from rra.application.usecases.budget import BudgetDesk
    from rra.domain.models.budget import BudgetSettings

    cfg = parts.feature_config("budget", BudgetSettings)
    if not cfg.enabled:
        return None
    return BudgetDesk(projects=parts.projects, runs=parts.runs, settings=cfg)
