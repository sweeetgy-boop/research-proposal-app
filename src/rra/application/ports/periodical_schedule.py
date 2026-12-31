"""예약 실행의 기록과 알림 받을 사람 (ADR 0147). 정하는 규칙과 실행은 다른 자리에 있다."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.application.ports.run_store import RunClaim
from rra.domain.models.periodical import ScheduledTry
from rra.domain.models.periodical_records import FailWhy


@runtime_checkable
class PeriodicalSchedulePort(Protocol):
    """읽지 못하면 `PeriodicalUnreadable` — 해 본 적 없는 것으로 치지 않는다."""

    def hold(self) -> RunClaim | None:
        """예약 실행은 한 번에 하나 — 다른 실행이 잡고 있으면 None. 프로세스가 죽으면 풀린다."""
        ...

    def held(self) -> bool: ...

    def tries(self) -> list[ScheduledTry]: ...

    def begin(self, found: ScheduledTry) -> bool:
        """이 차례를 해 보았다고 적는다. 이미 있으면 적지 않고 False — 두 프로세스가 함께 시작해도
        하나만 True."""
        ...

    def finish(self, found: ScheduledTry) -> None:
        """그 차례의 결과를 고쳐 적는다."""
        ...

    def explain(self, issue: str, why: FailWhy) -> None:
        """끝내지 못한 까닭을 차례의 기록과 **다른 자리에** 적는다 — 앞 버전도 기록을 읽게."""
        ...

    def whys(self) -> dict[str, str]:
        """호마다 까닭. 없거나 읽지 못하면 빈 것 — 까닭을 몰라도 결과는 보인다."""
        ...

    def warned_on(self) -> str:
        """기록을 읽지 못한다고 관리자에게 마지막으로 알린 날(ISO). 없거나 읽지 못하면 ""."""
        ...

    def warned(self, day: str) -> None: ...

    def watchers(self) -> list[str]:
        """초안 알림을 켠 사람의 소유자 키. 응답과 로그에 내지 않는다."""
        ...

    def watch(self, owner: str, on: bool) -> None: ...
