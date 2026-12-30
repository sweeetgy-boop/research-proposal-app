"""값만 같은 수가 어느 항목의 것인지 AI 에 묻기 (ADR 0137).

답을 받지 못한 문장에는 표시가 남는다. 이 물음이 실패해도 작업을 멈추지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.report_calls import Budget, CallLimit
from rra.domain.models.final_report_settings import NumberSettings
from rra.domain.models.source_doc import SourceDoc
from rra.domain.rules import number_target as rules
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.number_marks import Unclear


@dataclass(frozen=True)
class Sorted:
    same: tuple[Unclear, ...] = ()
    other: tuple[Unclear, ...] = ()  # 나머지는 알 수 없다
    silent: bool = False  # 답을 받지 못해 다 묻지 못했다 — 다시 누르면 다시 묻는다


class SortNumbers:
    def __init__(self, ask: ArgonFirst, system: str, cfg: NumberSettings, stop: int = 2):
        self._ask, self._system, self._cfg, self._stop = ask, system, cfg, stop

    async def __call__(
        self, items: Sequence[Unclear], docs: Mapping[str, SourceDoc], budget: Budget
    ) -> Sorted:
        same: list[Unclear] = []
        other: list[Unclear] = []
        size, silent = self._cfg.target_batch, False
        for n in range(self._cfg.max_target_calls):
            group = items[n * size : (n + 1) * size]
            if not group:
                break
            if budget.silent >= self._stop:
                silent = True
                break
            found = await self._one(group, docs, budget)
            if found is None:  # 답이 없으면 더 기다리지 않는다
                silent = True
                break
            for k, yes in found.items():
                (same if yes else other).append(group[k])
        return Sorted(tuple(same), tuple(other), silent)

    async def _one(
        self, group: Sequence[Unclear], docs: Mapping[str, SourceDoc], budget: Budget
    ) -> dict[int, bool] | None:
        def check(raw: str) -> tuple[Any, str | None]:
            found = rules.read(parse_object(raw), len(group))
            return (found, None) if found is not None else (None, "invalid")

        try:
            budget.take()
        except CallLimit:
            return None
        got = await self._ask.ask(rules.prompt(group, docs), system=self._system, check=check)
        budget.more(got.calls - 1)
        budget.silent = 0 if got.value is not None else budget.silent + 1
        return got.value
