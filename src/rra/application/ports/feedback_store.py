"""오류·건의 저장 포트 (ADR 0098).

접수 한 건(`FeedbackReport`)을 남기고 관리자 화면이 읽는다. 구현은 파일
(`adapters/feedback/file_store.py`, `data/feedback/reports/`)과 메모리(`adapters/fake/feedback.py`,
가짜 모드·시험). 저장값에는 보낸 사람의 소유자 키(가명)가 들어 있지만, 포트 밖으로 나가는 목록·
메일은 서비스가 `FeedbackReport.view()`(소유자 키 없음)로 바꿔 내보낸다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.feedback import FeedbackReport, FeedbackStatus


@runtime_checkable
class FeedbackStorePort(Protocol):
    def add(self, report: FeedbackReport, *, keep: int) -> None:
        """끝에 더하고 최근 keep 건만 남긴다."""
        ...

    def items(self) -> list[FeedbackReport]:
        """저장된 접수 전부 — 오래된 것이 앞. 이 버전이 읽지 못하는 줄은 빠진다(지우지는 않는다)."""
        ...

    def set_status(self, feedback_id: str, status: FeedbackStatus) -> FeedbackReport | None:
        """처리 상태를 바꾼다. 없는 번호면 None."""
        ...

    def times_of(self, key: str) -> list[str]:
        """그 접수 키(`intake`, 비어 있으면 `owner`)로 보낸 접수의 시각들(UTC ISO) — 접수 간격·하루
        건수 판정에 쓴다."""
        ...

    def guest_times(self) -> list[str]:
        """공용 계정이 보낸 접수의 시각들 — 공용 계정 전체 상한에 쓴다."""
        ...
