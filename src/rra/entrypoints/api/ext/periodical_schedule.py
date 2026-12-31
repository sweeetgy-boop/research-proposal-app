"""정기 보고서의 예약 REST (ADR 0147, 계약 docs/contracts/periodicals.md) — 서비스는
`ScheduleBoard`.

- GET /v1/periodicals/schedule          다음 시각과 지난 결과 — 관리자만
- PUT /v1/periodicals/notify `{on}`     초안 알림 받기 — 설정 `schedule.staff_notices` 가 켜져
  있을 때 사번 계정이 자기 것만 켜고 끈다. 꺼져 있으면 모두 403 이고 알림은 관리자에게만 간다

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
from rra.entrypoints.api.context import ADMIN_ONLY, ApiProblem
from rra.entrypoints.api.gated import gated

NEEDS_PROJECTS = False
PREFIXES = ("/v1/periodicals/schedule", "/v1/periodicals/notify")


class PeriodicalNotifyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool


def _label(issue: str) -> str:
    return periods.label(periods.period_of_id(issue))


def _last(found, why: str) -> dict[str, Any] | None:
    if found is None:
        return None
    return {
        "issue": found.issue,
        "label": _label(found.issue),
        "at": found.at,
        "result": found.result,
        "result_label": rules.RESULT_LABELS[found.result],
        "why": why,
        "cost_usd": found.cost_usd,
    }


def register(app, ctx) -> None:
    board = ctx.services["periodical_schedule"]
    base = f"{ctx.prefix}/periodicals"

    def maker(request: Request) -> None:
        if not flow.allows(ctx.require_login(request), "make"):
            raise HTTPException(403, ADMIN_ONLY)

    def watcher(request: Request) -> None:
        if not rules.may_watch(ctx.require_login(request), board.settings):
            raise HTTPException(403, rules.NOTICES_OFF)

    @gated(app, maker)("GET", f"{base}/schedule")
    async def periodical_schedule() -> dict[str, Any]:
        try:
            rows = board.status()
        except PeriodicalUnreadable as e:
            raise ApiProblem(409, str(e), code="periodical_unreadable") from None
        return {
            "kinds": [
                {
                    "kind": row.kind,
                    "label": periods.KIND_LABELS[row.kind],
                    "enabled": row.enabled,
                    "next_at": row.next_at.isoformat() if row.next_at else None,
                    "last": _last(row.last, row.why),
                    "missed": {"label": _label(row.missed), "text": rules.MISSED}
                    if row.missed
                    else None,
                }
                for row in rows
            ]
        }

    @gated(app, watcher)("PUT", f"{base}/notify")
    async def periodical_notify(request: Request, body: PeriodicalNotifyIn) -> dict[str, bool]:
        try:
            return {"on": board.watch(ctx.owner_key(request), body.on)}
        except PeriodicalUnreadable as e:
            raise ApiProblem(409, str(e), code="periodical_unreadable") from None
