"""자료와 다르다고 한 글을 한 번 다시 쓰기 (ADR 0147).

구현: `usecases/rewrite_periodical_texts.RewritePeriodicalTexts`(조립이 만들어 넘긴다).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from rra.domain.rules.periodical_compare import Fault


@runtime_checkable
class PeriodicalRewritePort(Protocol):
    async def rewrite(self, faults: Sequence[Fault]) -> list[str]:
        """차례대로 새 글 — 쓰지 못한 것은 빈칸. 실패해도 예외를 내지 않는다."""
        ...
