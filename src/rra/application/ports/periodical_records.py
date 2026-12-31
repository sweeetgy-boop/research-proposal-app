"""정기 보고서의 곁기록 포트 (ADR 0153). 읽거나 쓰지 못하면 `PeriodicalUnreadable`."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.periodical_records import Payment, Trail


@runtime_checkable
class PeriodicalRecordsPort(Protocol):
    def pay(self, payment: Payment) -> None:
        """한 줄을 덧붙인다. 앞에 적은 것은 고치지 않는다. 다른 프로세스와 함께 적어도 섞이지
        않는다."""
        ...

    def payments(self) -> tuple[list[Payment], int]:
        """적은 것 모두, 적은 차례대로. 둘째는 읽지 못한 줄의 수."""
        ...

    def trail(self, issue_id: str) -> Trail:
        """없으면 빈 것."""
        ...

    def save_trail(self, issue_id: str, trail: Trail) -> None: ...
