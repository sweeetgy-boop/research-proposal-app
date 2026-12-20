"""오류·건의 저장의 메모리 구현 (ADR 0098) — 가짜 모드(RRA_FAKE_LLM=1)·시험용. 파일 없음.

파일 구현(`adapters/feedback/file_store.py`)과 같은 포트 적합성 시험을 지난다.
`adapters/fake/__init__` 에서 내보내지 않는다(조립 확장이 이 모듈을 직접 import 한다).
"""

from __future__ import annotations

from rra.domain.models.feedback import FeedbackReport, FeedbackStatus
from rra.domain.rules import feedback as rules


class MemoryFeedbackStore:
    """FeedbackStorePort."""

    def __init__(self) -> None:
        self._rows: list[FeedbackReport] = []

    def add(self, report: FeedbackReport, *, keep: int) -> None:
        self._rows = rules.trim([*self._rows, report], keep)

    def items(self) -> list[FeedbackReport]:
        return list(self._rows)

    def set_status(self, feedback_id: str, status: FeedbackStatus) -> FeedbackReport | None:
        for index, row in enumerate(self._rows):
            if row.id == feedback_id:
                self._rows[index] = row.model_copy(update={"status": status})
                return self._rows[index]
        return None

    def times_of(self, key: str) -> list[str]:
        return [row.created_at for row in self._rows if (row.intake or row.owner) == key]

    def guest_times(self) -> list[str]:
        return [row.created_at for row in self._rows if row.account_kind == "guest"]
