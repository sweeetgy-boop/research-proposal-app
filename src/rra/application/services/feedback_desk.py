"""오류·건의 접수 창구 (ADR 0098) — 받고, 남기고, 관리자에게 알린다. AI 를 부르지 않는다.

- `submit`: 내용·종류를 규칙으로 확인하고(빈 글·너무 긴 글 거절), 경로의 번호를 가리고 화면 이름을
  정리한 뒤, 같은 사람의 접수 간격·하루 건수를 보고 저장한다. 저장하고 나서 알림 포트로 관리자 알림
  한 건(`audience="admin"`, `actor=<보낸 사람 소유자 키>`)을 보낸다 — 메일 보내기·1분 1통(같은
  actor)·실패 기록·한 번 다시 보내기는 알림 포트가 한다(ADR 0093). **알림이 실패하거나 꺼져 있어도
  접수는 성공이다.**
- `reports`·`set_status`·`count`: 관리자 화면과 사용 실적이 읽는다. 밖으로 나가는 값은 모두
  `FeedbackView`(소유자 키 없음).

로그에는 종류·계정 종류·결과 열거값만 남긴다(내용·화면 이름·소유자 키 없음).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from rra.application.ports.clock import NewToken, Stamp
from rra.application.ports.feedback_store import FeedbackStorePort
from rra.domain.models.feedback import (
    ID_BYTES,
    FeedbackReport,
    FeedbackStatus,
    FeedbackView,
    feedback_id,
)
from rra.domain.models.notification import Notification
from rra.domain.rules import feedback as rules

logger = logging.getLogger("rra.feedback")


class FeedbackThrottled(Exception):
    """같은 사람이 너무 자주(또는 하루 상한을 넘겨) 보냈다 — `reason` 은 열거값."""

    def __init__(self, reason: rules.BlockReason, retry_after: int):
        super().__init__(reason)
        self.reason: rules.BlockReason = reason
        self.retry_after = retry_after

    @property
    def message(self) -> str:
        return rules.BLOCK_MESSAGES[self.reason]


@dataclass(frozen=True)
class Accepted:
    """접수 결과 — 저장한 값(소유자 키 없음)과 알림을 맡겼는가(관리자 알림함에 들어갔는가)."""

    report: FeedbackView
    notified: bool


def _utc(stamp: str) -> datetime:
    at = datetime.fromisoformat(stamp)
    return at if at.tzinfo is not None else at.replace(tzinfo=UTC)


class FeedbackDesk:
    def __init__(
        self,
        store: FeedbackStorePort,
        notifier: Any,
        settings: rules.FeedbackSettings,
        *,
        version: str = "",
        clock: Stamp,
        new_token: NewToken,  # 접수 번호
    ) -> None:
        self.store = store
        self.notifier = notifier  # NotifierPort (None 이면 알리지 않는다)
        self.settings = settings
        self.version = version
        self.clock = clock
        self._new_token = new_token
        self._lock = asyncio.Lock()  # 같은 프로세스 안의 접수 간격 판정과 저장을 한 번에 하나씩

    # ── 접수 ───────────────────────────────────────────────
    async def submit(
        self,
        *,
        owner: str,
        principal_kind: object,
        kind: object,
        text: object,
        path: object,
        screen: object,
        session: object = None,
    ) -> Accepted:
        """접수 한 건. 받을 수 없으면 `rules.FeedbackRejected`(내용) 또는
        `FeedbackThrottled`(간격). session 은 세션 쿠키 원문 — 공용 계정의 접수 키를 만드는 데만
        쓰고(해시 앞 16자) 저장하지 않는다."""
        checked_kind = rules.check_kind(kind)
        body = rules.clean_text(text, self.settings.max_chars)
        masked = rules.mask_path(path)
        account = rules.account_kind(principal_kind)
        async with self._lock:
            now = _utc(self.clock())
            key = rules.intake_key(owner, account, session)
            sent = await asyncio.to_thread(self.store.times_of, key)
            blocked = rules.intake_block(sent, now, self.settings)
            if blocked is None and account == "guest":
                guests = await asyncio.to_thread(self.store.guest_times)
                blocked = rules.guest_block(guests, now, self.settings)
            if blocked is not None:
                logger.info("feedback.throttled account=%s reason=%s", account, blocked)
                raise FeedbackThrottled(blocked, rules.retry_after(blocked, self.settings))
            report = FeedbackReport(
                id=feedback_id(self._new_token(ID_BYTES)),
                kind=checked_kind,
                text=body,
                screen=rules.screen_name(screen, masked),
                path=masked,
                account_kind=account,
                created_at=now.isoformat(timespec="seconds"),
                app_version=rules.version_text(self.version),
                owner=owner,
                intake="" if key == owner else key,
            )
            await asyncio.to_thread(self.store.add, report, keep=self.settings.keep)
        view = report.view()
        notified = await self._notify(view, owner)
        logger.info(
            "feedback.accepted kind=%s account=%s notified=%s", view.kind, account, notified
        )
        return Accepted(view, notified)

    async def _notify(self, view: FeedbackView, owner: str) -> bool:
        """관리자 알림 — 예외를 밖으로 내지 않는다(알림이 접수를 실패시키지 않는다)."""
        if self.notifier is None:
            return False
        note = Notification(
            audience="admin",
            kind="feedback",
            title=rules.inbox_title(view),
            link=rules.ADMIN_LINK,
            actor=owner,
            mail=rules.mail_note(view),
        )
        try:
            deliveries = await self.notifier.notify(note)
        except Exception as exc:  # noqa: BLE001 — 알림 포트는 예외를 내지 않지만, 내더라도 접수는 산다
            logger.warning("feedback.notify_failed error=%s", type(exc).__name__)
            return False
        return any(d.channel == "admin" and d.status == "sent" for d in deliveries or [])

    # ── 관리자 화면·사용 실적 ──────────────────────────────
    async def reports(
        self, *, status: str | None = None, limit: int | None = None
    ) -> list[FeedbackView]:
        """최근 것이 앞. status 를 주면 그 상태만. 소유자 키는 없다."""
        rows = rules.newest_first(await asyncio.to_thread(self.store.items))
        if status is not None:
            rows = [r for r in rows if r.status == status]
        cap = self.settings.list_limit if limit is None else max(0, min(limit, 1000))
        return [r.view() for r in rows[:cap]]

    async def totals(self) -> dict[str, int]:
        """상태별 건수 {"new": n, "seen": n, "done": n} 와 전체."""
        out = dict.fromkeys(rules.STATUSES, 0)
        for row in await asyncio.to_thread(self.store.items):
            out[row.status] += 1
        return {**out, "total": sum(out.values())}

    async def set_status(self, feedback_id: str, status: FeedbackStatus) -> FeedbackView | None:
        if not rules.is_feedback_id(feedback_id) or status not in rules.STATUSES:
            return None
        changed = await asyncio.to_thread(self.store.set_status, feedback_id, status)
        return changed.view() if changed is not None else None

    async def count(self, since: date | None = None, until: date | None = None) -> dict[str, int]:
        """기간(한국 날짜, 양끝 포함) 안의 종류별 건수 `{"bug": n, "idea": n}` — 사용 실적(B8)이
        `await svc.count(since, until)` 로 쓴다."""
        return rules.count_by_kind(await asyncio.to_thread(self.store.items), since, until)
