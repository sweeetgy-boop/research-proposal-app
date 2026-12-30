"""AI 비용을 재는 포트 (ADR 0147). `with meter.measure() as tally:` 안에서 부른 외부 AI 의 비용이
`tally` 에 쌓인다 — 다시 보낸 것과 답 없이 끊긴 것까지. 실패하거나 취소되어도 그때까지의 값이
남는다."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass
class CostTally:
    usd: float = 0
    calls: int = 0  # 외부로 보낸 횟수
    estimated: int = 0  # 그 가운데 단가나 사용량을 몰라 넉넉히 어림한 횟수


@runtime_checkable
class LLMCostMeterPort(Protocol):
    def measure(self) -> AbstractContextManager[CostTally]: ...
