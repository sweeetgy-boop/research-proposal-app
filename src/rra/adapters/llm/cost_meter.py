"""LLMCostMeterPort 구현 — 부른 자리마다 따로 잰다 (ADR 0147).

`openai_compat` 가 요청 하나가 끝날 때 `note` 를 부른다. 재고 있는 자리가 없으면 아무 일도 없다 —
단계마다 하나씩 나눠 쓰는 호출 객체를 바꾸지 않고, 같은 때에 도는 다른 일의 비용이 섞이지 않는다.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from typing import Any

from rra.adapters.llm import _payload
from rra.adapters.llm._endpoint import LOCAL_PROVIDERS
from rra.application.ports.llm_cost import CostTally
from rra.domain.models.llm_price import PriceTable
from rra.domain.rules.llm_price import text_cost

_measuring: ContextVar[tuple[PriceTable, CostTally] | None] = ContextVar(
    "rra_llm_cost", default=None
)


class LLMCostMeter:
    def __init__(self, prices: PriceTable):
        self._prices = prices

    def measure(self) -> AbstractContextManager[CostTally]:
        return self._measure()

    @contextmanager
    def _measure(self) -> Iterator[CostTally]:
        tally = CostTally()
        token = _measuring.set((self._prices, tally))
        try:
            yield tally
        finally:
            _measuring.reset(token)


def note(provider: str, payload: Mapping[str, Any], data: Any = None) -> None:
    """보낸 요청 하나. `data` 가 없으면 답을 받지 못한 것 — 청구되었을 수 있어 어림해 넣는다."""
    here = _measuring.get()
    if here is None or provider.lower() in LOCAL_PROVIDERS:
        return
    prices, tally = here
    chars = sum(len(str(m.get("content") or "")) for m in payload.get("messages") or [])
    cost = text_cost(
        prices,
        str(payload.get("model") or ""),
        _payload.extract_usage(data),
        chars=chars,
        max_tokens=int(payload.get("max_tokens") or 0),
    )
    tally.usd += cost.usd
    tally.calls += 1
    tally.estimated += cost.estimated
