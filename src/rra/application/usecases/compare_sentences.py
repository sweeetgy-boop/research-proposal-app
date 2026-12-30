"""글을 바탕 글과 견주는 AI — `SentenceComparePort`·`SourceComparePort` 의 구현 (ADR 0145·0147).

묻는 글의 모양은 연구보고서의 견주기와 같은 규칙(`rules/report_compare`)을, 답 읽기는 편집 화면의
규칙(`rules/edit_compare`)을 쓴다. 정기 보고서는 조립이 자기 갈래의 읽기와 물을 것을 넘긴다.
지시문은 조립이 넘긴다. 묶음을 한꺼번에 묻고,
상한을 넘거나 답이 없으면 그 물음은 답이 없는 것으로 둔다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from rra.application.ports.edit_ai import EditAiPort
from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.rules import edit_compare
from rra.domain.rules import report_compare as rules
from rra.domain.rules.llm_output import parse_object

logger = logging.getLogger("rra.editor.compare")


class CompareSentences:
    def __init__(
        self,
        ask: EditAiPort,
        system: str,
        cfg: CompareSettings,
        *,
        read: Callable[[Any, Sequence[rules.Item]], dict[int, Any] | None] = edit_compare.read,
        look_for: Mapping[str, str] = edit_compare.LOOK_FOR,
    ):
        self._ask, self._system, self._cfg = ask, system, cfg
        self._read, self._look_for = read, look_for

    async def compare(self, items: Sequence[rules.Item]) -> dict[int, Any]:
        groups = rules.batches(items, self._cfg)[: self._cfg.max_calls_per_chapter]
        found = await asyncio.gather(*(self._one([items[n] for n in g]) for g in groups))
        return {
            group[k]: one
            for group, answers in zip(groups, found, strict=True)
            for k, one in answers.items()
        }

    async def _one(self, items: Sequence[rules.Item]) -> dict[int, Any]:
        def check(raw: str) -> tuple[Any, str | None]:
            found = self._read(parse_object(raw), items)
            return (found, None) if found is not None else (None, "invalid")

        try:
            res = await self._ask.ask(
                rules.prompt(items, self._look_for), system=self._system, check=check
            )
        except Exception as exc:  # noqa: BLE001 — 견주지 못해도 고친 글은 보인다
            logger.warning("editor.compare_failed error=%s", type(exc).__name__)
            return {}
        return res.value or {}
