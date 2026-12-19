"""알림 갈래 정하기 (ADR 0093) — `NotifierPort` 의 구현. 기능은 `notify(알림)` 만 부른다.

    사용자 알림 → 앱 안 알림함
                 + 메일(메일 설정 있음 AND 사번 계정 AND 주소 등록 AND 받지 않기 아님
                        AND 묶음 제한 통과)
    관리자 알림 → 관리자 알림함
                 + 메일(메일 설정 있음 AND FEEDBACK_EMAIL_TO 있음 AND 묶음 제한 통과)

- 판단은 `domain/rules/notify`(순수 함수), 여기는 순서와 기록만.
- **알림 실패는 호출한 기능을 실패시키지 않는다** — 어떤 갈래가 예외를 내도 `notify` 는 예외 없이
  `Delivery` 목록을 돌려준다.
- 메일은 한 번 보내 보고, 실패하면 기록(시각·종류·오류 종류 — 주소·본문 없음)한 뒤 뒤에서 **한 번**
  다시 보낸다(`TaskRunner`). 그래도 실패면 기록만 남긴다.
- 직원에게 가는 메일의 제목·본문은 `rules.user_mail(앱 주소)` — 알림 내용이 들어가지 않는다.
- 로그에는 알림 종류·갈래·사유(열거값)만 남긴다. 주소·제목·본문·소유자 키는 남기지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from rra.application.ports.notifier import (
    InboxPort,
    MailFailureLogPort,
    MailSenderPort,
    MailSendError,
    PrefsPort,
)
from rra.application.ports.task_runner import TaskRunner
from rra.domain.models.notification import Delivery, MailFailure, Notification, NotifyPrefs
from rra.domain.rules import notify as rules

logger = logging.getLogger("rra.notify")


def _utcnow() -> datetime:
    return datetime.now(UTC)


async def _no_sleep(_seconds: float) -> None:
    return None


class NotifyRouter:
    """알림 하나를 갈래로 나눠 보낸다. 조립이 갈래 구현(어댑터)을 끼운다."""

    def __init__(
        self,
        *,
        inbox: InboxPort,
        prefs: PrefsPort,
        admin_inbox: InboxPort,
        mail: MailSenderPort,
        failures: MailFailureLogPort,
        tasks: TaskRunner,
        setup: rules.MailSetup,
        settings: rules.NotifySettings | None = None,
        app_url: str = "",
        admin_to: str | None = None,
        clock: Callable[[], datetime] = _utcnow,
        sleep: Callable[[float], Awaitable[None]] = _no_sleep,
    ) -> None:
        self.inbox, self.prefs, self.admin_inbox = inbox, prefs, admin_inbox
        self.mail, self.failures, self.tasks = mail, failures, tasks
        self.setup = setup
        self.settings = settings or rules.NotifySettings()
        self.app_url = rules.clean_app_url(app_url)
        self._admin_to = admin_to if rules.is_mail_address(admin_to) else None
        self.clock, self._sleep = clock, sleep
        # 묶음 제한 — {받는 쪽 단위: 마지막으로 보낸 시각}
        self._last_mail: dict[str, datetime] = {}
        self._last_ok: dict[str, datetime] = {}  # {받는 쪽 단위: 마지막으로 실제로 보낸 시각}
        self._retries: set[str] = set()  # 뒤에서 다시 보내는 중인 것(실행기 열쇠)
        self._retry_seq = 0

    # ── 상태 (값은 내보내지 않는다) ─────────────────────────
    @property
    def mail_ready(self) -> bool:
        """직원 알림 메일을 보낼 수 있는가 — 설정이 다 있고 보내는 쪽도 준비됐다."""
        return bool(self.setup.ready and self.mail.ready)

    @property
    def effective_setup(self) -> rules.MailSetup:
        if self.mail.ready:
            return self.setup
        return rules.MailSetup(False, False, self.setup.missing, self.setup.invalid)

    # ── NotifierPort ───────────────────────────────────────
    async def notify(self, notification: Notification) -> list[Delivery]:
        try:
            return await self._notify(notification)
        except Exception as exc:  # noqa: BLE001 — 알림이 호출한 기능을 실패시키지 않는다
            logger.warning("notify.failed error=%s", type(exc).__name__)
            return [Delivery(channel="inapp", status="failed", reason="store_failed")]

    async def _notify(self, notification: Notification) -> list[Delivery]:
        if not isinstance(notification, Notification):
            logger.warning("notify.refused reason=type")
            return [Delivery(channel="inapp", status="failed", reason="invalid")]
        admin = notification.audience == "admin"
        box_channel = "admin" if admin else "inapp"
        why = rules.problem(notification)
        if why is not None:
            logger.warning("notify.refused kind=%s reason=%s", notification.kind, why)
            return [Delivery(channel=box_channel, status="failed", reason="invalid")]
        now = self.clock()
        stamped = notification.model_copy(
            update={"created_at": notification.created_at or now.isoformat(), "read_at": None}
        )
        out = [self._store(stamped, admin=admin)]
        out.append(await self._mail(stamped, now))
        return out

    # ── 알림함 ─────────────────────────────────────────────
    def _store(self, notification: Notification, *, admin: bool) -> Delivery:
        channel = "admin" if admin else "inapp"
        try:
            if admin:
                self.admin_inbox.add(
                    rules.ADMIN_BOX, notification, keep=self.settings.admin_inbox_keep
                )
            else:
                self.inbox.add(str(notification.user), notification, keep=self.settings.inbox_keep)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "notify.store_failed kind=%s channel=%s error=%s",
                notification.kind,
                channel,
                type(exc).__name__,
            )
            return Delivery(channel=channel, status="failed", reason="store_failed")
        return Delivery(channel=channel, status="sent")

    # ── 메일 ───────────────────────────────────────────────
    def _plan(self, notification: Notification, now: datetime | None) -> rules.MailDecision:
        """보낼지와 받는 주소. now 가 None 이면 묶음 제한을 보지 않는다(다시 보내기)."""
        prefs: NotifyPrefs | None = None
        if notification.audience == "user":
            prefs = self.prefs.load_prefs(str(notification.user))
        held = False
        if now is not None:
            last = self._last_mail.get(rules.throttle_key(notification))
            held = rules.throttled(last, now, self.settings.throttle_seconds)
        decision = rules.mail_route(notification, prefs, self.effective_setup, is_throttled=held)
        if decision.send and notification.audience == "admin":
            if self._admin_to is None:
                return rules.MailDecision(False, "no_admin_address")
            return rules.MailDecision(True, "", self._admin_to)
        return decision

    def _text(self, notification: Notification) -> tuple[str, str]:
        if notification.audience == "admin":
            return rules.admin_mail(notification.mail, self.app_url)
        return rules.user_mail(self.app_url)  # 알림 내용은 넘기지 않는다

    async def _mail(self, notification: Notification, now: datetime) -> Delivery:
        try:
            decision = self._plan(notification, now)
        except Exception as exc:  # noqa: BLE001 — 설정을 못 읽으면 메일만 건너뛴다
            logger.warning("notify.mail.plan_failed error=%s", type(exc).__name__)
            return Delivery(channel="mail", status="skipped", reason="no_address")
        if not decision.send or decision.to is None:
            return Delivery(channel="mail", status="skipped", reason=decision.reason)
        key = rules.throttle_key(notification)
        self._last_mail[key] = now  # 실패해도 센다(몰아 보내기 방지)
        subject, body = self._text(notification)
        error = await self._send(decision.to, subject, body)
        if error is None:
            self._last_ok[key] = now
            return Delivery(channel="mail", status="sent")
        self._record(notification, error, attempt=1, final=False)
        self._retry_later(notification, now)
        return Delivery(channel="mail", status="failed", reason="send_failed")

    async def _send(self, to: str, subject: str, body: str) -> str | None:
        """보내고 None, 실패면 오류 종류."""
        try:
            await self.mail.send(to, subject, body)
        except MailSendError as exc:
            return exc.kind
        except Exception:  # noqa: BLE001
            return "other"
        return None

    def _record(self, notification: Notification, error: str, *, attempt: int, final: bool) -> None:
        logger.warning(
            "notify.mail.failed kind=%s audience=%s error=%s attempt=%d",
            notification.kind,
            notification.audience,
            error,
            attempt,
        )
        try:
            self.failures.record(
                MailFailure(
                    at=self.clock().isoformat(),
                    audience=notification.audience,
                    kind=notification.kind,
                    error=error,  # type: ignore[arg-type]
                    attempt=attempt,
                    final=final,
                ),
                keep=self.settings.failure_keep,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify.mail.record_failed error=%s", type(exc).__name__)

    def _retry_later(self, notification: Notification, first_at: datetime) -> None:
        try:
            coro = self._retry(notification, first_at)
            # 알림 번호만으로는 겹칠 수 있다(같은 알림을 받는 사람만 바꿔 여러 번 보내는 기능)
            self._retry_seq += 1
            key = f"notify-mail-{notification.id}-{self._retry_seq}"
            try:
                self.tasks.submit(key, coro)
            except Exception:
                coro.close()
                raise
            self._retries.add(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify.mail.retry_not_scheduled error=%s", type(exc).__name__)

    async def _retry(self, notification: Notification, first_at: datetime) -> None:
        """한 번만 다시 보낸다. 그 사이 받지 않기를 켰거나 주소를 지웠으면 보내지 않는다. 그 사이
        같은 받는 쪽에 다른 메일이 실제로 갔으면 역시 보내지 않는다(묶음 제한 — 알림함에는 있다)."""
        try:
            await self._sleep(float(self.settings.retry_delay_seconds))
            key = rules.throttle_key(notification)
            sent_since = self._last_ok.get(key)
            if sent_since is not None and sent_since > first_at:
                return
            decision = self._plan(notification, None)
            if not decision.send or decision.to is None:
                return
            subject, body = self._text(notification)
            now = self.clock()
            self._last_mail[key] = now
            error = await self._send(decision.to, subject, body)
            if error is not None:
                self._record(notification, error, attempt=2, final=True)
            else:
                self._last_ok[key] = now
        except Exception as exc:  # noqa: BLE001 — 뒤에서 도는 일이 조용히 죽지 않게 종류만 남긴다
            logger.warning("notify.mail.retry_failed error=%s", type(exc).__name__)

    async def drain(self) -> int:
        """뒤에서 다시 보내는 메일이 끝날 때까지 기다린다 — 기다린 건수. 한 번 돌고 끝나는 명령
        (`rra notify run-daily`)이 프로세스를 닫기 전에 부른다. API 는 부르지 않는다."""
        waited = 0
        for key in sorted(self._retries):
            self._retries.discard(key)
            if not self.tasks.is_running(key):
                continue
            try:
                await self.tasks.wait(key)
            except Exception as exc:  # noqa: BLE001
                logger.warning("notify.mail.retry_failed error=%s", type(exc).__name__)
            waited += 1
        return waited
