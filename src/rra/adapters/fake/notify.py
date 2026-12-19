"""알림 갈래의 메모리 구현 (ADR 0093) — 가짜 모드(RRA_FAKE_LLM=1)·시험용. 파일·네트워크 없음.

가짜 모드에서는 **실제 메일을 보내지 않는다** — `MemoryMailSender` 가 보낸 것으로 치고 기억만 한다.
파일 구현(`adapters/notify`)과 같은 포트 적합성 시험을 지난다.
"""

from __future__ import annotations

from collections.abc import Collection

from rra.application.ports.notifier import MailSendError
from rra.domain.models.notification import JobRun, MailFailure, Notification, NotifyPrefs
from rra.domain.rules import notify as rules


class MemoryInbox:
    """InboxPort(사용자 알림함) + PrefsPort."""

    def __init__(self) -> None:
        self._boxes: dict[str, list[Notification]] = {}
        self._prefs: dict[str, NotifyPrefs] = {}

    @staticmethod
    def _check(box: str) -> str:
        if not rules.is_user_key(box):
            raise ValueError("알림함 이름이 소유자 키가 아닙니다.")
        return box

    def add(self, box: str, notification: Notification, *, keep: int) -> None:
        rows = self._boxes.setdefault(self._check(box), [])
        rows.append(notification)
        self._boxes[box] = rules.trim(rows, keep)

    def items(self, box: str) -> list[Notification]:
        return list(self._boxes.get(self._check(box), []))

    def mark_read(self, box: str, ids: Collection[str] | None, at: str) -> int:
        wanted = None if ids is None else set(ids)
        rows = self._boxes.get(self._check(box), [])
        changed = 0
        for index, row in enumerate(rows):
            if row.read_at or (wanted is not None and row.id not in wanted):
                continue
            rows[index] = row.model_copy(update={"read_at": at})
            changed += 1
        return changed

    def load_prefs(self, user: str) -> NotifyPrefs:
        return self._prefs.get(self._check(user), NotifyPrefs())

    def save_prefs(self, user: str, prefs: NotifyPrefs) -> None:
        self._prefs[self._check(user)] = prefs


class MemoryAdminInbox(MemoryInbox):
    """InboxPort(관리자 알림함 하나) + MailFailureLogPort."""

    def __init__(self) -> None:
        super().__init__()
        self._failures: list[MailFailure] = []

    @staticmethod
    def _check(box: str) -> str:
        if box != rules.ADMIN_BOX:
            raise ValueError("관리자 알림함이 아닙니다.")
        return box

    def record(self, failure: MailFailure, *, keep: int) -> None:
        self._failures = rules.trim([*self._failures, failure], keep)

    def recent(self, limit: int = 20) -> list[MailFailure]:
        return list(reversed(self._failures))[: max(0, limit)]

    def count(self) -> int:
        return len(self._failures)


class MemoryMailSender:
    """MailSenderPort — 보낸 것으로 치고 기억만 한다. `ready` 는 조립이 정한다(메일 설정 상태)."""

    def __init__(self, *, ready: bool = True) -> None:
        self.ready = ready
        self.sent: list[dict[str, str]] = []

    async def send(self, to: str, subject: str, body: str) -> None:
        if not self.ready:
            raise MailSendError("other")
        self.sent.append({"to": to, "subject": subject, "body": body})


class MemoryJobState:
    def __init__(self) -> None:
        self._runs: dict[str, JobRun] = {}

    def load(self) -> dict[str, JobRun]:
        return dict(self._runs)

    def save(self, name: str, run: JobRun) -> None:
        self._runs[name] = run

    def claim(self, name: str, run: JobRun) -> bool:
        last = self._runs.get(name)
        if last is not None and last.date >= run.date:
            return False
        self._runs[name] = run
        return True
