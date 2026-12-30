"""알림함 읽기·알림 설정·관리자 화면의 알림 요약 (ADR 0093) — REST 가 부르는 쪽.

보내기는 `NotifyRouter`(NotifierPort), 여기는 읽기와 설정이다. 같은 갈래 구현을 함께 쓴다.

- 사용자 알림함은 **본인만** 연다(관리자도 남의 알림함을 열지 않는다) — 호출하는 쪽이 본인의 소유자
  키를 준다. 남의 알림 번호로 읽음 표시를 하면 "없는 알림"(False)이다.
- 메일 주소는 **사번 계정만** 넣을 수 있고 `@korail.com` 만 저장한다(`rules.normalize_work_mail`).
- 관리자 요약은 메일 설정 상태(참/거짓·빠진 항목 **이름**)와 관리자 알림함, 메일 실패 건수.
  직원의 메일 주소·소유자 키는 어떤 값으로도 돌려주지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from rra.application.ports.clock import Stamp
from rra.application.ports.notifier import InboxPort, MailFailureLogPort, PrefsPort
from rra.domain.models.notification import MailFailure, Notification, NotifyPrefs
from rra.domain.models.principal import Principal
from rra.domain.rules import notify as rules


class AddressNotAllowed(Exception):
    """사번 계정이 아닌데 메일 주소를 넣으려 했다."""


class NotWorkMail(Exception):
    """사내 업무메일 주소가 아니다."""


@dataclass(frozen=True)
class InboxView:
    items: list[Notification]  # 최근 것이 앞
    unread: int
    total: int


@dataclass(frozen=True)
class PrefsView:
    prefs: NotifyPrefs
    can_mail: bool  # 이 계정이 메일 알림을 받을 수 있는 종류인가(사번 계정)
    mail_ready: bool  # 서버가 메일을 보낼 수 있는가


@dataclass(frozen=True)
class AdminOverview:
    notifications_on: bool
    setup: rules.MailSetup
    missing: list[str]  # 화면 "메일 설정 필요"에 보일 항목 이름
    inbox: InboxView
    failure_count: int
    failures: list[MailFailure] = field(default_factory=list)  # 최근 것이 앞


class NotificationCenter:
    def __init__(
        self,
        *,
        inbox: InboxPort,
        prefs: PrefsPort,
        admin_inbox: InboxPort,
        failures: MailFailureLogPort,
        setup: rules.MailSetup,
        mail_ready: Callable[[], bool],
        clock: Stamp,
    ) -> None:
        self.inbox, self.prefs, self.admin_inbox = inbox, prefs, admin_inbox
        self.failures, self.setup, self.clock = failures, setup, clock
        self._mail_ready = mail_ready

    @property
    def mail_ready(self) -> bool:
        return bool(self._mail_ready())

    # ── 본인 알림함 ────────────────────────────────────────
    @staticmethod
    def _view(items: list[Notification], limit: int) -> InboxView:
        recent = list(reversed(items))
        return InboxView(recent[: max(1, limit)], rules.unread_count(items), len(items))

    def my_inbox(self, user: str, *, limit: int = 50) -> InboxView:
        if not rules.may_open_inbox(user, user):
            return InboxView([], 0, 0)
        return self._view(self.inbox.items(user), limit)

    def mark_read(self, user: str, notification_id: str) -> bool:
        """본인 알림함에 그 알림이 있으면 읽음으로 하고 True. 남의 알림·없는 알림은 False."""
        if not rules.may_open_inbox(user, user) or not rules.is_notification_id(notification_id):
            return False
        if not any(item.id == notification_id for item in self.inbox.items(user)):
            return False
        self.inbox.mark_read(user, [notification_id], self.clock())
        return True

    def mark_all_read(self, user: str) -> int:
        if not rules.may_open_inbox(user, user):
            return 0
        return self.inbox.mark_read(user, None, self.clock())

    # ── 알림 설정 ──────────────────────────────────────────
    def my_prefs(self, who: Principal, user: str) -> PrefsView:
        prefs = self.prefs.load_prefs(user) if rules.is_user_key(user) else NotifyPrefs()
        can = rules.may_set_address(who)
        if not can:  # 사번 계정이 아니면 주소를 갖지 않는다(파일에 남아 있어도 보이지 않는다)
            prefs = NotifyPrefs(mail_off=prefs.mail_off)
        return PrefsView(prefs, can, self.mail_ready)

    def save_prefs(
        self, who: Principal, user: str, *, email: str | None, mail_off: bool
    ) -> PrefsView:
        """주소는 사번 계정만(아니면 AddressNotAllowed), `@korail.com` 만(아니면 NotWorkMail).
        빈 값은 "주소 지우기"다."""
        address: str | None = None
        if email is not None and email.strip():
            if not rules.may_set_address(who):
                raise AddressNotAllowed
            address = rules.normalize_work_mail(email)
            if address is None:
                raise NotWorkMail
        if not rules.is_user_key(user):
            raise AddressNotAllowed
        self.prefs.save_prefs(user, NotifyPrefs(email=address, mail_off=bool(mail_off)))
        return self.my_prefs(who, user)

    # ── 관리자 ─────────────────────────────────────────────
    def admin_overview(self, *, limit: int = 50, failure_limit: int = 10) -> AdminOverview:
        return AdminOverview(
            notifications_on=True,
            setup=self.setup,
            missing=rules.missing_mail_settings(self.setup),
            inbox=self._view(self.admin_inbox.items(rules.ADMIN_BOX), limit),
            failure_count=self.failures.count(),
            failures=self.failures.recent(failure_limit),
        )

    def admin_mark_read(self, notification_id: str) -> bool:
        if not rules.is_notification_id(notification_id):
            return False
        if not any(i.id == notification_id for i in self.admin_inbox.items(rules.ADMIN_BOX)):
            return False
        self.admin_inbox.mark_read(rules.ADMIN_BOX, [notification_id], self.clock())
        return True

    def admin_mark_all_read(self) -> int:
        return self.admin_inbox.mark_read(rules.ADMIN_BOX, None, self.clock())


def overview_without_notifications(setup: rules.MailSetup) -> AdminOverview:
    """알림 기능이 꺼져 있을 때의 관리자 요약 — 메일 설정 상태만."""
    return AdminOverview(
        notifications_on=False,
        setup=setup,
        missing=rules.missing_mail_settings(setup),
        inbox=InboxView([], 0, 0),
        failure_count=0,
    )


class AdminDesk:
    """관리자 화면 틀이 읽는 것 — 알림 기능이 꺼져 있어도(center 가 None) 화면은 열린다."""

    def __init__(
        self,
        *,
        center: NotificationCenter | None,
        setup: rules.MailSetup,
        jobs: Any = None,
        photo_check: Callable[[], str] | None = None,  # 주간 사진 점검의 마지막 결과 (ADR 0144)
    ) -> None:
        self.center, self.setup, self.jobs, self.photo_check = center, setup, jobs, photo_check

    def overview(self) -> AdminOverview:
        if self.center is None:
            return overview_without_notifications(self.setup)
        return self.center.admin_overview()

    def mark_read(self, notification_id: str) -> bool:
        return self.center is not None and self.center.admin_mark_read(notification_id)

    def mark_all_read(self) -> int:
        return self.center.admin_mark_all_read() if self.center is not None else 0

    def photo_line(self) -> str | None:
        """마지막 사진 점검 한 줄. 점검이 꺼져 있으면 None."""
        return self.photo_check() if self.photo_check is not None else None

    def job_rows(self) -> list[dict[str, str]]:
        """하루 한 번 할 일의 마지막 실행 [{label, date, status}] — 내부 이름은 주지 않는다."""
        return self.jobs.rows() if self.jobs is not None else []
