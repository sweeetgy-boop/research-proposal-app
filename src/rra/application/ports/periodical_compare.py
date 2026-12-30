"""정기 보고서의 글을 자료와 견주기 (ADR 0147).

구현: `usecases/compare_periodical_texts.ComparePeriodicalTexts`(조립이 만들어 넘긴다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, runtime_checkable

from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.report_compare import Item


@runtime_checkable
class PeriodicalComparePort(Protocol):
    async def compare(self, items: Sequence[Item]) -> Mapping[int, Sequence[Doubt]]:
        """{물음의 차례: 다르다고 한 것 — 같다고 했으면 빈 목록}. 답을 받지 못한 물음은 넣지 않는다.
        실패해도 예외를 내지 않는다."""
        ...
