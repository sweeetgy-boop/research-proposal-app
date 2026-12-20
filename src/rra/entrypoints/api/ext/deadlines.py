"""기한 관리 REST (ADR 0096) — 서비스는 `application/usecases/deadlines.Deadlines`.

- `GET /v1/deadlines`: 내 과제 전체의 다가오는 기한(날짜순) — 과제 이름·기한 이름·날짜·남은 날·근거
  조항·생략 가능·덧붙임, 날짜가 모자라 기한을 다 셈하지 못한 과제. 관리자 토큰은 모든 과제.
- `GET /v1/deadlines/rules`: 계산 규칙 표(이름·산식·근거 조항·앱의 해석) — 화면 "기한 계산 방법".
- `GET /v1/deadlines/projects/{project_id}`: 과제 하나의 기한 표(지난 기한 포함) — 과제 폴더 패널.
  남의 과제·없는 과제는 404(`ctx.own_project`).

과제 응답(`/v1/projects…`)의 기한 목록·다음 기한에는 `ctx.add_deadline_source` 로 합치고, 하루 한 번
`ctx.add_daily_job` 으로 기한 알림을 보낸다. 남은 날 수는 서버가 셈해 준다(화면은 날짜를
셈하지 않는다).
AI 호출·검색이 없고 POST 경로도 없다.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import Request

from rra.domain.models.project import Project
from rra.domain.models.research_deadline import ResearchDeadline
from rra.domain.rules import research_deadlines as rules

UNTITLED = "제목 미정"


def deadline_view(deadline: ResearchDeadline, today: date) -> dict[str, Any]:
    return {
        "key": deadline.key,
        "kind": deadline.kind,
        "label": deadline.label,
        "date": deadline.date.isoformat(),
        "days_left": rules.days_left(deadline, today),
        "basis": deadline.basis,
        "optional": deadline.optional,
        "note": deadline.note,
        # 기준일(중간보고회의 50% 경과 시점) — 날짜는 값으로만, 표기는 화면이 정한다
        "reference": (
            {"label": deadline.reference_label, "date": deadline.reference_date.isoformat()}
            if deadline.reference_date is not None
            else None
        ),
    }


def _project_brief(ctx: Any, project: Project) -> dict[str, Any]:
    return {"project_id": project.id, "project_title": ctx.clean(project.title or "") or UNTITLED}


def register(app, ctx) -> None:
    svc = ctx.services["deadlines"]
    base = f"{ctx.prefix}/deadlines"

    # 과제 응답의 기한 목록에 합친다 — key 는 과제 폴더의 "완료예정일"(due_on)과 겹치지 않는다
    ctx.add_deadline_source("deadlines", svc.source)

    async def send_deadline_notices(today: date) -> None:
        await svc.send_notices(today)

    ctx.add_daily_job("deadlines", send_deadline_notices, label="기한 알림")

    @app.get(base)
    async def my_deadlines(request: Request) -> dict[str, Any]:
        """내 과제 전체의 다가오는 기한 — 끝난(완료·보관) 과제는 뺀다. 관리자는 모든 과제."""
        who = ctx.require_login(request)
        owners = ctx.projects.owners() if who.is_admin else [ctx.owner_key(request)]
        today = ctx.today()
        board = svc.board(owners, today)
        return {
            "today": today.isoformat(),
            "deadlines": [
                {**_project_brief(ctx, row.project), **deadline_view(row.deadline, today)}
                for row in board.rows
            ],
            "undated": [
                {**_project_brief(ctx, p), "hint": rules.hint(p.started_on, p.due_on)}
                for p in board.undated
            ],
            "truncated": board.truncated,
            "notes": list(rules.GENERAL_NOTES),
        }

    @app.get(f"{base}/rules")
    async def deadline_rules(request: Request) -> dict[str, Any]:
        """기한 계산 방법 — 이름·산식·근거 조항·앱의 해석."""
        ctx.require_login(request)
        return {
            "rules": [
                {
                    "kind": rule.kind,
                    "label": rule.label,
                    "formula": rule.formula,
                    "basis": rule.basis,
                    "needs": list(rule.needs),
                    "app_reading": rule.app_reading,
                }
                for rule in rules.RULES
            ],
            "notes": list(rules.GENERAL_NOTES),
        }

    @app.get(f"{base}/projects/{{project_id}}")
    async def project_deadlines(request: Request, project_id: str) -> dict[str, Any]:
        """과제 하나의 기한 표 — 지난 기한도 함께(남은 날이 음수). 날짜가 모자라면 안내."""
        ctx.require_login(request)
        _owner, project = ctx.own_project(request, project_id)
        today = ctx.today()
        table = svc.table(project)
        return {
            "project_id": project.id,
            "started_on": project.started_on.isoformat() if project.started_on else None,
            "due_on": project.due_on.isoformat() if project.due_on else None,
            "today": today.isoformat(),
            "deadlines": [deadline_view(d, today) for d in table.deadlines],
            "hint": table.hint,
            "notes": list(rules.GENERAL_NOTES),
        }
