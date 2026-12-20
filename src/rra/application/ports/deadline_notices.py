"""기한 알림을 보낸 기록 (ADR 0096) — 같은 날 같은 기한을 두 번 알리지 않기 위한 표.

하루 일은 하루 한 번 돌지만 손으로 다시 돌릴 수 있다(`rra notify run-daily --force`). 그때도 이미
보낸 알림은 건너뛰게 (날짜, 받는 사람, 과제, 기한 key) 를 남긴다. 받는 사람은 소유자 키(가명)다 —
이름·사번·과제 제목은 담지 않는다.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable


@runtime_checkable
class DeadlineNoticeLogPort(Protocol):
    def sent(self, day: date, user: str, project_id: str, key: str) -> bool:
        """그 날 그 기한의 알림을 이미 보냈는가."""
        ...

    def record(self, day: date, user: str, project_id: str, key: str) -> None:
        """보냈다고 적는다(같은 것을 두 번 적어도 한 줄). 오래된 날의 기록은 지워도 된다."""
        ...
