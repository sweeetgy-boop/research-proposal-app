"""한 줄 평가 저장의 메모리 구현 (ADR 0131) — 가짜 모드·시험용. 파일 없음."""

from __future__ import annotations

from rra.domain.models.rating import RatingAnswer, RatingTotals
from rra.domain.rules import ratings as rules


class MemoryRatingStore:
    """RatingStorePort."""

    def __init__(self) -> None:
        self._asked: set[str] = set()
        self._closed: set[str] = set()
        self._totals: RatingTotals = {}

    def claim(self, mark: str) -> bool:
        if mark in self._asked:
            return False
        self._asked.add(mark)
        return True

    def close(self, mark: str) -> bool:
        if mark not in self._asked or mark in self._closed:
            return False
        self._closed.add(mark)
        return True

    def add(self, month: str, kind: str, answer: RatingAnswer) -> None:
        self._totals = rules.add(self._totals, month, kind, answer)

    def totals(self) -> RatingTotals:
        return {month: dict(rows) for month, rows in self._totals.items()}
