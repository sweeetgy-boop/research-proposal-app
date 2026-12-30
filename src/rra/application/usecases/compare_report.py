"""쓴 문장을 원문과 한 번 더 견주기 (ADR 0137) — 확실한 표시는 지우지 않는다.

AI 의 답을 받지 못하거나 상한에 닿으면 규칙의 표시를 남기고, 견주지 못한 문장이 있는 문단마다
"원문과 견주지 못했습니다" 를 한 번 표시하고, 장마다 그 사실을 알린다. 이미 쓴 글을 버리거나
작업을 멈추지 않는다(멈춤은 그대로 위로 간다). 잇달아 답이 없으면
그 작업의 남은 견주기는 묻지 않는다 — 장마다 기다림이 쌓이지 않게.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.report_calls import Budget, CallLimit, together
from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.models.final_report_work import Missing
from rra.domain.rules import report_compare as rules
from rra.domain.rules import report_writing as writing
from rra.domain.rules.llm_output import parse_object

FAILED = "AI 견주기를 하지 못했습니다. 규칙으로 찾은 곳만 표시했습니다."
SKIPPED = "AI 가 {n}문장을 견주지 못했습니다. 그 문장은 규칙으로 찾은 것만 표시했습니다."
STOPPED = (
    "AI 가 잇달아 답하지 않아 남은 문장은 견주지 않았습니다. 규칙으로 찾은 곳만 표시했습니다."
)
PARTLY = "글이 많아 AI 견주기를 다 하지 못했습니다. 남은 곳은 규칙으로 찾은 것만 표시했습니다."


class CompareReport:
    def __init__(self, ask: ArgonFirst, system: str, cfg: CompareSettings):
        self._ask, self._system, self._cfg = ask, system, cfg

    async def __call__(
        self,
        checked: Sequence[writing.Checked],
        where: str,
        name: str,
        budget: Budget,
        gate: asyncio.Semaphore,
        keep: bool = False,
    ) -> tuple[list[writing.Checked], list[Missing]]:
        """keep: 규칙의 의심을 지우지 않는다(요약문의 근거는 이미 한 번 쓴 글이라
        같아 보이기 쉽다)."""
        out = list(checked)
        spots = writing.to_compare(out)
        if not spots:
            return out, []
        items = [item for _, item in spots]
        groups = rules.batches(items, self._cfg)
        asked = groups[: self._cfg.max_calls_per_chapter]

        answered: set[int] = set()

        async def one(group: list[int]) -> int | None:
            """답하지 않은 문장의 수. 답을 아예 받지 못했으면 None."""
            async with gate:
                if budget.silent >= self._cfg.stop_after_silent:  # 더 기다려도 답이 없을 것이다
                    return None
                found = await self._one([items[n] for n in group], budget)
            for k, doubts in (found or {}).items():
                at, item = spots[group[k]]
                answered.add(group[k])
                out[at] = writing.settle(out[at], item.sentence, doubts, keep)
            return len(group) - len(found) if found is not None else None

        left = await together(one(g) for g in asked)
        silent: dict[int, set[str]] = {}
        for n, (at, item) in enumerate(spots):
            if n not in answered:
                silent.setdefault(at, set()).add(item.sentence)
        for at, sentences in silent.items():
            out[at] = writing.not_compared(out[at], sentences)
        if any(n is None for n in left) and budget.silent >= self._cfg.stop_after_silent:
            return out, [Missing(kind="text", reason=STOPPED, name=name, where=where)]
        if any(n is None for n in left):
            return out, [Missing(kind="text", reason=FAILED, name=name, where=where)]
        if len(asked) < len(groups):
            return out, [Missing(kind="text", reason=PARTLY, name=name, where=where)]
        if skipped := sum(left):
            reason = SKIPPED.format(n=skipped)
            return out, [Missing(kind="text", reason=reason, name=name, where=where)]
        return out, []

    async def _one(self, items: Sequence[rules.Item], budget: Budget) -> dict[int, Any] | None:
        def check(raw: str) -> tuple[Any, str | None]:
            found = rules.read(parse_object(raw), items)
            return (found, None) if found is not None else (None, "invalid")

        try:
            budget.take()
        except CallLimit:
            return None
        got = await self._ask.ask(rules.prompt(items), system=self._system, check=check)
        budget.more(got.calls - 1)
        budget.silent = 0 if got.value is not None else budget.silent + 1
        return got.value
