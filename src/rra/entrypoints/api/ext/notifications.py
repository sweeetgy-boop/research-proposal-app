"""알림 REST (ADR 0093) — 본인 알림함과 알림 설정. 서비스는 `NotificationCenter`.

- 알림함은 **본인 것만**: 경로에 사용자 이름이 없고, 남의 알림 번호로 읽음 표시를 하면 404.
- 메일 주소는 **사번 계정만** 넣을 수 있고(공용 계정·관리자 토큰은 403) `@korail.com` 만
  저장한다(422).
  응답에는 본인의 주소만 나간다 — 남의 주소·사번은 어떤 응답에도 없다.
- 메일을 보낼 수 있는지(`mail_ready`)를 함께 준다 — 화면이 "메일 알림은 아직 준비되지 않았습니다"를
  보일 수 있게. 설정 항목의 이름·값은 여기 내보내지 않는다(관리자 화면만 이름을 본다).
"""

from __future__ import annotations

from typing import Any

from fastapi import Query, Request
from pydantic import BaseModel, ConfigDict, Field

from rra.application.services.notification_center import (
    AddressNotAllowed,
    InboxView,
    NotWorkMail,
    PrefsView,
)
from rra.domain.models.notification import Notification
from rra.domain.rules import notify as rules

NEEDS_PROJECTS = False  # 과제 폴더가 꺼져 있어도 알림은 산다

NOT_FOUND = "알림을 찾을 수 없습니다."
STAFF_ONLY_MAIL = "메일 알림은 사번 계정으로 로그인한 사람만 받을 수 있습니다."
WORK_MAIL_ONLY = "사내 업무메일(@korail.com) 주소만 넣을 수 있습니다."


class PrefsIn(BaseModel):
    """알림 설정 — 주소를 비우면(null·빈 값) 지운다."""

    model_config = ConfigDict(extra="forbid")

    email: str | None = Field(default=None, max_length=200)
    mail_off: bool = False


def item_view(ctx: Any, item: Notification) -> dict[str, Any]:
    return {
        "id": item.id,
        "kind": item.kind,
        "kind_label": rules.kind_label(item.kind),
        "title": ctx.clean(item.title),
        "link": rules.safe_link(item.link) or "/",
        "created_at": item.created_at,
        "read": item.read,
    }


def inbox_view(ctx: Any, view: InboxView) -> dict[str, Any]:
    return {
        "items": [item_view(ctx, item) for item in view.items],
        "unread": view.unread,
        "total": view.total,
    }


def prefs_view(view: PrefsView) -> dict[str, Any]:
    return {
        "email": view.prefs.email,  # 본인의 주소만
        "mail_off": view.prefs.mail_off,
        "can_mail": view.can_mail,
        "mail_ready": view.mail_ready,
    }


def register(app, ctx) -> None:
    center = ctx.services["notifications"]
    base = f"{ctx.prefix}/notifications"

    @app.get(base)
    async def my_notifications(
        request: Request, limit: int = Query(default=50, ge=1, le=200)
    ) -> dict[str, Any]:
        """본인 알림함 — 최근 것이 앞, 안 읽은 수."""
        ctx.require_login(request)
        return inbox_view(ctx, center.my_inbox(ctx.owner_key(request), limit=limit))

    @app.post(f"{base}/read-all")
    async def read_all(request: Request) -> dict[str, Any]:
        ctx.require_login(request)
        marked = center.mark_all_read(ctx.owner_key(request))
        return {"marked": marked, "unread": 0}

    @app.post(f"{base}/{{notification_id}}/read")
    async def read_one(request: Request, notification_id: str):
        """읽음 표시 — 남의 알림·없는 알림은 같은 404."""
        ctx.require_login(request)
        user = ctx.owner_key(request)
        if not center.mark_read(user, notification_id):
            return ctx.problem(404, NOT_FOUND)
        return {"ok": True, "unread": center.my_inbox(user, limit=1).unread}

    @app.get(f"{base}/prefs")
    async def my_prefs(request: Request) -> dict[str, Any]:
        who = ctx.require_login(request)
        return prefs_view(center.my_prefs(who, ctx.owner_key(request)))

    @app.put(f"{base}/prefs")
    async def save_prefs(request: Request, body: PrefsIn):
        """[저장] — 주소는 사번 계정만(403), `@korail.com` 만(422)."""
        who = ctx.require_login(request)
        try:
            view = center.save_prefs(
                who, ctx.owner_key(request), email=body.email, mail_off=body.mail_off
            )
        except AddressNotAllowed:
            return ctx.problem(403, STAFF_ONLY_MAIL)
        except NotWorkMail:
            return ctx.problem(422, WORK_MAIL_ONLY)
        return prefs_view(view)
