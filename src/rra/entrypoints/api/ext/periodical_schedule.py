"""정기 보고서의 예약 REST (ADR 0147, 계약 docs/contracts/periodicals.md) — 서비스는
`ScheduleBoard`. 직원과 관리자만 본다.

- GET /v1/periodicals/schedule          다음 시각과 지난 결과, 내가 초안 알림을 받는가
- PUT /v1/periodicals/notify `{on}`     초안 알림 받기 — 사번 계정이 자기 것만 켜고 끈다

알림을 받는 다른 사람은 수도 보이지 않는다. 예약을 켜고 끄는 것은 설정 파일이다.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict

from rra.application.ports.periodical_store import PeriodicalUnreadable
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_schedule as rules
from rra.entrypoints.api.context import STAFF_ONLY, ApiProblem

NEEDS_PROJECTS = False
PREFIXES = ("/v1/periodicals/schedule", "/v1/periodicals/notify")


class PeriodicalNotifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


def _last(found) -> dict[str, Any] | None:
    if found is None:
        return None
    return {
        "issue": found.issue,
        "label": periods.label(periods.period_of_id(found.issue)),
        "at": found.at,
        "result": found.result,
        "result_label": rules.RESULT_LABELS[found.result],
        "cost_usd": found.cost_usd,
    }


def register(app, ctx) -> None:
    board = ctx.services["periodical_schedule"]
    base = f"{ctx.prefix}/periodicals"

    @app.get(f"{base}/schedule")
    async def periodical_schedule(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        if not flow.allows(who, "see_draft"):
            raise HTTPException(403, STAFF_ONLY)
        try:
            rows = board.status()
            can_watch = rules.may_watch(who)
            watching = can_watch and board.watching(ctx.owner_key(request))
        except PeriodicalUnreadable as e:
            raise ApiProblem(409, str(e), code="periodical_unreadable") from None
        return {
            "kinds": [
                {
                    "kind": row.kind,
                    "label": periods.KIND_LABELS[row.kind],
                    "enabled": row.enabled,
                    "next_at": row.next_at.isoformat() if row.next_at else None,
                    "last": _last(row.last),
                }
                for row in rows
            ],
            "can_watch": can_watch,
            "watching": watching,
        }

    @app.put(f"{base}/notify")
    async def periodical_notify(request: Request, body: PeriodicalNotifyIn) -> dict[str, bool]:
        if not rules.may_watch(ctx.require_login(request)):
            raise HTTPException(403, STAFF_ONLY)
        try:
            return {"on": board.watch(ctx.owner_key(request), body.on)}
        except PeriodicalUnreadable as e:
            raise ApiProblem(409, str(e), code="periodical_unreadable") from None
