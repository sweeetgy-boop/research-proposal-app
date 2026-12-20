"""사용 실적 REST (ADR 0101) — **관리자 토큰만**(사번·공용 계정 403, 로그인 전 401). 서비스는
`UsageStats`. AI 호출 없음.

`GET /v1/admin/usage?since=&until=&group=day|week|month&include_test=false` — 기간은 한국 날짜, 양끝
포함, 최대 366일(설정 `max_days`). 안 주면 오늘까지 최근 30일·일 단위. 응답은 건수뿐이다 —
소유자 키·사번·제목·과제명·본문은 어디에도 없다:

    {period: {since, until, group, days}, include_test, work_docs,
     users: {total, staff, guest, admin}, proposals: {created, finalized},
     documents: [{kind, label, count|null}], features: [{feature, label, count|null}],
     feedback: {bug, idea} | null, series: [{start, end, users, proposals, documents|null}]}

count·documents 가 null 이면 셀 수 없는 칸이다(과제 폴더가 꺼짐·그 기록이 없음). 오류·건의 기능이
꺼져 있으면 feedback 이 null.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import Request

from rra.domain.models.usage_stats import UsageSummary
from rra.domain.rules.usage_stats import PeriodRejected

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져도 산다 — 작업 문서 칸만 빈칸
PREFIXES = ("/v1/admin/usage",)  # 꺼졌을 때 404 로 막는 주소


def usage_view(summary: UsageSummary) -> dict[str, Any]:
    """응답 — 모델의 칸을 그대로(건수·날짜·정해진 이름표만)."""
    data = summary.model_dump(mode="json")
    return {
        "period": {
            "since": data["since"],
            "until": data["until"],
            "group": data["group"],
            "days": (summary.until - summary.since).days + 1,
        },
        "include_test": data["include_test"],
        "work_docs": data["work_docs"],
        "users": data["users"],
        "proposals": data["proposals"],
        "documents": data["documents"],
        "features": data["features"],
        "feedback": data["feedback"],
        "series": data["series"],
    }


def register(app, ctx) -> None:
    stats = ctx.services["usage"]

    @app.get(f"{ctx.prefix}/admin/usage")
    async def usage(
        request: Request,
        since: date | None = None,
        until: date | None = None,
        group: str | None = None,
        include_test: bool = False,
    ) -> dict[str, Any]:
        """기간별 사용자 수·문서 종류별 작성 건수·기능별 사용 건수·오류·건의 건수."""
        ctx.require_admin(request)
        try:
            summary = await stats(
                since,
                until,
                group,
                today=ctx.today(),
                include_test=include_test,
                feedback=ctx.services.get("feedback"),
            )
        except PeriodRejected as exc:
            return ctx.problem(422, exc.message, code="usage_period")
        return usage_view(summary)
