"""한 줄 평가 저장의 메모리 구현 (ADR 0131) — 가짜 모드·시험용. 파일 없음."""

from __future__ import annotations

import secrets

from rra.domain.models.rating import RatingAnswer, RatingTotals
from rra.domain.rules import ratings as rules


class MemoryRatingKey:
    """RatingSecretPort — 앱이 도는 동안만 쓰는 비밀."""

    def __init__(self) -> None:
        self._value = secrets.token_bytes(32)

    def secret(self) -> bytes:
        return self._value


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

    def add(self, kind: str, answer: RatingAnswer, *, batch: int) -> None:
        self._totals = rules.add(self._totals, kind, answer, batch=batch)

    def totals(self) -> RatingTotals:
        return dict(self._totals)
