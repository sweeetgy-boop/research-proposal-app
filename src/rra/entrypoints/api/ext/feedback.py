"""오류·건의 REST (ADR 0098) — 서비스는 `FeedbackDesk`. AI 를 부르지 않는다.

- `POST /v1/feedback` — 로그인한 누구나(사번·공용 계정·관리자). `{kind, text, path, screen}`
  → 201 `{id}`. 경로는 서버가 다시 가린다(번호 조각 → `:id`, 물음표 뒤 버림 — 웹을 믿지 않는다).
  화면 이름은 한 줄로 정리만 한다. 관리자 알림(알림함 + 메일)이 실패하거나 꺼져 있어도 접수는 201.
- 관리자 토큰만(그 밖은 403): `GET /v1/admin/feedback`(최근순 목록 — **보낸 사람의 소유자 키는
  없다**),
  `POST /v1/admin/feedback/{id}/status`(seen|done), `GET /v1/admin/feedback/summary?since&until`
  (종류별 건수 — 사용 실적이 쓴다).

관리자 화면 틀(`admin`)이 꺼지면 `/v1/admin/…` 전체가 404 다 — 그때는 접수만 산다.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import Query, Request
from pydantic import BaseModel, ConfigDict, Field

from rra.application.services.feedback_desk import FeedbackThrottled
from rra.domain.models.feedback import FeedbackView
from rra.domain.rules import feedback as rules

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 오류·건의는 산다
PREFIXES = ("/v1/feedback", "/v1/admin/feedback")  # 꺼졌을 때 404 로 막는 주소

SESSION_COOKIE = "rra_session"
NOT_FOUND = "접수 건을 찾을 수 없습니다."
BAD_RANGE = "기간이 맞지 않습니다. 시작일이 끝일보다 늦습니다."


class FeedbackReportIn(BaseModel):
    """접수 한 건 — 글 길이·종류는 규칙이 다시 본다(여기 상한은 몸통 크기만 막는다)."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=10)
    text: str = Field(max_length=20_000)
    path: str = Field(default="", max_length=2_000)
    screen: str = Field(default="", max_length=500)


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["seen", "done"]


def report_view(ctx: Any, view: FeedbackView) -> dict[str, Any]:
    """관리자 목록의 한 줄 — 소유자 키 없음. 사용자 글은 `ctx.clean` 을 거친다."""
    return {
        "id": view.id,
        "kind": view.kind,
        "kind_label": rules.kind_label(view.kind),
        "text": ctx.clean(view.text),
        "screen": ctx.clean(view.screen),
        "path": view.path,
        "account_kind": view.account_kind,
        "account_label": rules.account_label(view.account_kind),
        "created_at": view.created_at,
        "app_version": view.app_version,
        "status": view.status,
        "status_label": rules.status_label(view.status),
    }


def register(app, ctx) -> None:
    desk = ctx.services["feedback"]
    base = f"{ctx.prefix}/feedback"
    admin = f"{ctx.prefix}/admin/feedback"

    @app.post(base, status_code=201)
    async def submit(request: Request, body: FeedbackReportIn):
        """[오류·건의] 접수. 내용이 비었거나 너무 길면 422, 너무 자주 보내면 429(Retry-After)."""
        who = ctx.require_login(request)
        try:
            accepted = await desk.submit(
                owner=ctx.owner_key(request),
                principal_kind=who.kind,
                kind=body.kind,
                text=body.text,
                path=body.path,
                screen=body.screen,
                session=request.cookies.get(
                    SESSION_COOKIE
                ),  # 공용 계정 접수 키용 — 서비스가 해시만 쓴다
            )
        except rules.FeedbackRejected as exc:
            return ctx.problem(422, exc.message, code=f"feedback_{exc.reason}")
        except FeedbackThrottled as exc:
            response = ctx.problem(429, exc.message, code=f"feedback_{exc.reason}")
            response.headers["Retry-After"] = str(exc.retry_after)
            return response
        return {"id": accepted.report.id}

    @app.get(admin)
    async def list_reports(
        request: Request,
        status: Literal["new", "seen", "done"] | None = None,
        limit: int | None = Query(default=None, ge=1, le=1000),
    ) -> dict[str, Any]:
        ctx.require_admin(request)
        rows = await desk.reports(status=status, limit=limit)
        return {"items": [report_view(ctx, row) for row in rows], "counts": await desk.totals()}

    @app.get(f"{admin}/summary")
    async def summary(request: Request, since: date | None = None, until: date | None = None):
        """기간(한국 날짜, 양끝 포함) 안의 종류별 건수 — 사용 실적(B8)이 쓴다."""
        ctx.require_admin(request)
        if since is not None and until is not None and since > until:
            return ctx.problem(422, BAD_RANGE)
        return await desk.count(since, until)

    @app.post(f"{admin}/{{feedback_id}}/status")
    async def set_status(request: Request, feedback_id: str, body: StatusIn):
        ctx.require_admin(request)
        changed = await desk.set_status(feedback_id, body.status)
        if changed is None:
            return ctx.problem(404, NOT_FOUND)
        return report_view(ctx, changed)
