"""알림 포트 (ADR 0093).

- `NotifierPort` — 기능(기한·공유·오류·건의 …)이 알림을 보내는 **유일한 입구**. 알림이 실패해도
  호출한 기능은 실패하지 않는다: 예외를 밖으로 내지 않고 갈래별 결과(`Delivery`)로 돌려준다.
- 갈래 포트 — 구현은 `adapters/notify/` 의 셋(앱 안 알림·사내 업무메일·관리자 알림):
  `InboxPort`(알림함 저장·목록·읽음 표시), `PrefsPort`(받는 사람의 알림 설정),
  `MailSenderPort`(메일 한 통), `MailFailureLogPort`(메일 실패 기록 — 주소·본문 없음).
- `JobStatePort` — "하루 한 번 할 일"의 마지막 실행 날짜.

알림함 이름(box)은 사용자 알림함이면 소유자 키, 관리자 알림함이면 `rules.notify.ADMIN_BOX`.
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol, runtime_checkable

from rra.domain.models.notification import (
    Delivery,
    JobRun,
    MailError,
    MailFailure,
    Notification,
    NotifyPrefs,
)


class MailSendError(Exception):
    """메일을 보내지 못했다 — 오류 **종류**만 담는다(주소·서버 응답 문구 없음)."""

    def __init__(self, kind: MailError = "other"):
        super().__init__(kind)
        self.kind: MailError = kind


@runtime_checkable
class NotifierPort(Protocol):
    async def notify(self, notification: Notification) -> list[Delivery]:
        """알림 하나를 갈래(앱 안 알림함·메일·관리자 알림함)로 보낸다. 예외를 내지 않는다."""
        ...


@runtime_checkable
class InboxPort(Protocol):
    def add(self, box: str, notification: Notification, *, keep: int) -> None:
        """알림함 끝에 더하고 최근 keep 건만 남긴다."""
        ...

    def items(self, box: str) -> list[Notification]:
        """알림함의 알림 — 오래된 것이 앞. 없는 알림함은 빈 목록."""
        ...

    def mark_read(self, box: str, ids: Collection[str] | None, at: str) -> int:
        """읽음 표시(ids 가 None 이면 전부). 새로 읽음이 된 건수를 돌려준다."""
        ...


@runtime_checkable
class PrefsPort(Protocol):
    def load_prefs(self, user: str) -> NotifyPrefs:
        """없으면 기본값(주소 없음·받지 않기 꺼짐)."""
        ...

    def save_prefs(self, user: str, prefs: NotifyPrefs) -> None: ...


@runtime_checkable
class MailSenderPort(Protocol):
    @property
    def ready(self) -> bool:
        """보낼 준비가 됐는가(설정이 있다)."""
        ...

    async def send(self, to: str, subject: str, body: str) -> None:
        """받는 사람 한 명에게 글자 메일 한 통. 실패하면 MailSendError(종류)."""
        ...


@runtime_checkable
class MailFailureLogPort(Protocol):
    def record(self, failure: MailFailure, *, keep: int) -> None: ...

    def recent(self, limit: int = 20) -> list[MailFailure]:
        """최근 것이 앞."""
        ...

    def count(self) -> int: ...


@runtime_checkable
class JobStatePort(Protocol):
    def load(self) -> dict[str, JobRun]:
        """{일 이름: 마지막 실행}. 없거나 읽을 수 없으면 빈 표."""
        ...

    def save(self, name: str, run: JobRun) -> None: ...

    def claim(self, name: str, run: JobRun) -> bool:
        """그 일의 기록이 run.date 보다 앞날이거나 없을 때만 run 을 적고 True — 읽고 쓰기를 한 번에
        (API 의 주기 확인과 손으로 돌린 명령이 같은 날 같은 일을 함께 잡지 못하게)."""
        ...
