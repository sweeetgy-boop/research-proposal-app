"""정기 보고서의 글을 자료와 견주는 AI — `PeriodicalComparePort` 의 구현 (ADR 0147).

묻는 글의 모양과 답 읽기는 연구보고서의 견주기와 같은 규칙(`rules/report_compare`)을 쓴다. 갈래도
답의 모양도 편집 화면의 견주기(`compare_sentences`)와 다르다. 갈래와 지시문은 조립이 넘긴다.
묶음을 한꺼번에 묻고, 상한을 넘거나 답이 없으면 그 물음은 답이 없는 것으로 둔다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from rra.application.ports.edit_ai import EditAiPort
from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.rules import report_compare as rules
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.report_checks import Doubt

logger = logging.getLogger("rra.periodical")


class ComparePeriodicalTexts:
    def __init__(
        self,
        ask: EditAiPort,
        system: str,
        cfg: CompareSettings,
        *,
        kinds: Mapping[str, str],
        look_for: Mapping[str, str],
    ):
        self._ask, self._system, self._cfg = ask, system, cfg
        self._kinds, self._look_for = kinds, look_for

    async def compare(self, items: Sequence[rules.Item]) -> dict[int, list[Doubt]]:
        groups = rules.batches(items, self._cfg)[: self._cfg.max_calls_per_chapter]
        found = await asyncio.gather(*(self._one([items[n] for n in g]) for g in groups))
        return {
            group[k]: doubts
            for group, answer in zip(groups, found, strict=True)
            for k, doubts in answer.items()
        }

    async def _one(self, items: Sequence[rules.Item]) -> dict[int, list[Doubt]]:
        def check(raw: str) -> tuple[Any, str | None]:
            found = rules.read(parse_object(raw), items, self._kinds, own=True)
            return (found, None) if found is not None else (None, "invalid")

        try:
            res = await self._ask.ask(
                rules.prompt(items, self._look_for), system=self._system, check=check
            )
        except Exception as exc:  # noqa: BLE001 — 답이 없으면 "견주지 못함" 이다
            logger.warning("periodical.compare_failed error=%s", type(exc).__name__)
            return {}
        return res.value or {}
