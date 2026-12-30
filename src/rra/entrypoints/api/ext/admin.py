"""관리자 화면 틀 REST (ADR 0093) — **관리자 토큰만**(그 밖은 403). 서비스는 `AdminDesk`.

`GET /v1/admin/overview`: 메일 설정 여부와 빠진 항목의 **이름**(값은 없다), 관리자 알림함, 메일 실패
건수·최근 기록(시각·종류·오류 종류), 하루 한 번 할 일의 마지막 실행. 직원의 메일 주소·사번·소유자
키는 내보내지 않는다. 다른 기능은 자기 경로를 `/v1/admin/<기능>…` 아래에 더한다
(`ctx.require_admin`).
"""

from __future__ import annotations

from typing import Any

from fastapi import Request

from rra.application.services.notification_center import AdminOverview
from rra.domain.models.notification import MailNote, Notification
from rra.domain.rules import notify as rules
from rra.entrypoints.api.ext.notifications import inbox_view

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 관리자 화면은 산다

NOT_FOUND = "알림을 찾을 수 없습니다."
JOB_STATUS = {"ok": "완료", "failed": "실패", "started": "도는 중이거나 멈춤", "": "아직 돌지 않음"}
TEST_TITLE = "시험 알림 — 관리자 화면에서 보냄"
TEST_MAIL = MailNote(
    subject="[Research Studio] 시험 알림",
    lines=["관리자 화면에서 보낸 시험 알림입니다.", "이 메일이 왔다면 메일 설정이 맞습니다."],
)
# 시험 알림의 메일 결과 — 화면에 보일 말(사유 코드는 내보내지 않는다)
QUEUED = "메일을 보내는 중입니다 — 실패하면 아래 메일 실패 기록에 남습니다."
NOTIFY_OFF = "알림 기능이 꺼져 있습니다. 시험 알림을 보내지 않았습니다."
MAIL_RESULT = {
    "mail_not_ready": "메일 설정이 없어 메일은 보내지 않았습니다.",
    "no_admin_address": "받을 주소 설정이 없어 메일은 보내지 않았습니다.",
    "throttled": "메일은 1분에 한 통만 보냅니다. 잠시 뒤에 다시 눌러 주십시오.",
    "send_failed": "메일을 보내도록 맡기지 못했습니다. 잠시 뒤에 다시 눌러 주십시오.",
}
MAIL_RESULT_OTHER = "메일은 보내지 않았습니다."


def overview_view(
    ctx: Any, view: AdminOverview, jobs: list[dict[str, str]], photo_check: str | None
) -> dict[str, Any]:
    return {
        "mail": {
            "ready": view.setup.ready,
            "admin_ready": view.setup.admin_ready,
            "missing": list(view.missing),  # 항목 이름만
        },
        "notifications": {"enabled": view.notifications_on, **inbox_view(ctx, view.inbox)},
        "mail_failures": {
            "count": view.failure_count,
            "recent": [
                {
                    "at": failure.at,
                    "kind_label": rules.kind_label(failure.kind),
                    "to_admin": failure.audience == "admin",
                    "error_label": rules.mail_error_label(failure.error),
                    "final": failure.final,
                    "note_label": rules.retry_note(attempt=failure.attempt, final=failure.final),
                }
                for failure in view.failures
            ],
        },
        "daily_jobs": [
            {
                "label": ctx.clean(row.get("label", "")),
                "date": row.get("date", ""),
                "status_label": JOB_STATUS.get(row.get("status", ""), "알 수 없음"),
            }
            for row in jobs
        ],
        "photo_check": photo_check,  # 주간 사진 점검의 마지막 결과 (꺼져 있으면 null)
    }


def register(app, ctx) -> None:
    desk = ctx.services["admin"]
    base = f"{ctx.prefix}/admin"

    @app.get(f"{base}/overview")
    async def overview(request: Request) -> dict[str, Any]:
        ctx.require_admin(request)
        return overview_view(ctx, desk.overview(), desk.job_rows(), desk.photo_line())

    @app.post(f"{base}/notifications/test")
    async def send_test(request: Request) -> dict[str, Any]:
        """시험 알림 — 관리자 알림함에 한 건을 넣고, 메일 설정이 있으면 관리자 주소로 한 통을
        뒤에서 보낸다(응답은 기다리지 않는다 — 실패하면 메일 실패 기록에 남는다).
        배포 뒤 메일 설정을 확인하는 단추다. 알림 기능이 꺼져 있으면 아무것도 보내지 않는다."""
        ctx.require_admin(request)
        note = Notification(
            audience="admin",
            kind="system",
            title=TEST_TITLE,
            link="/admin",
            actor=ctx.owner_key(request),
            mail=TEST_MAIL,
        )
        deliveries = await ctx.notifier.notify(note)
        if not deliveries:  # 알림 기능이 꺼져 있다(자리 표시) — 아무것도 보내지 않았다
            return {"stored": False, "mailed": False, "message": NOTIFY_OFF}
        stored = any(d.channel == "admin" and d.status == "sent" for d in deliveries)
        mail = next((d for d in deliveries if d.channel == "mail"), None)
        # 메일은 뒤에서 보낸다 — 여기서 아는 것은 "맡겼다"까지다(결과는 메일 실패 기록)
        queued = mail is not None and mail.status == "queued"
        reason = mail.reason if mail is not None else "mail_not_ready"
        message = QUEUED if queued else MAIL_RESULT.get(reason, MAIL_RESULT_OTHER)
        return {"stored": stored, "mailed": queued, "message": message}

    @app.post(f"{base}/notifications/read-all")
    async def read_all(request: Request) -> dict[str, Any]:
        ctx.require_admin(request)
        return {"marked": desk.mark_all_read(), "unread": 0}

    @app.post(f"{base}/notifications/{{notification_id}}/read")
    async def read_one(request: Request, notification_id: str):
        ctx.require_admin(request)
        if not desk.mark_read(notification_id):
            return ctx.problem(404, NOT_FOUND)
        return {"ok": True, "unread": desk.overview().inbox.unread}
