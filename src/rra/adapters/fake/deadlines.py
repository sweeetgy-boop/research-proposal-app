"""기한 알림을 보낸 기록의 메모리 구현 (ADR 0096) — 가짜 모드(RRA_FAKE_LLM=1)·시험용. 파일 없음."""

from __future__ import annotations

from datetime import date


class MemoryDeadlineNoticeLog:
    def __init__(self) -> None:
        self.rows: set[tuple[str, str, str, str]] = set()

    def sent(self, day: date, user: str, project_id: str, key: str) -> bool:
        return (day.isoformat(), user, project_id, key) in self.rows

    def record(self, day: date, user: str, project_id: str, key: str) -> None:
        self.rows.add((day.isoformat(), user, project_id, key))
