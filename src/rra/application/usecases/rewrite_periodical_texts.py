"""자료와 다르다고 한 글을 한 번 다시 쓰는 AI — `PeriodicalRewritePort` 의 구현 (ADR 0147).

새 글이 옳은지는 여기서 보지 않는다. 부르는 쪽(`services/periodical_compare`)이 규칙과 견주기를 다시
거친다.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

from rra.application.ports.edit_ai import EditAiPort
from rra.domain.rules import periodical_compare as rules
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.periodical_answers import broken

logger = logging.getLogger("rra.periodical")


class RewritePeriodicalTexts:
    def __init__(self, ask: EditAiPort, system: str, sentence_chars: int):
        self._ask, self._system, self._limit = ask, system, sentence_chars

    async def rewrite(self, faults: Sequence[rules.Fault]) -> list[str]:
        asked = faults[: rules.REWRITES]
        blank = [""] * len(faults)
        if not asked:
            return blank

        def check(raw: str) -> tuple[Any, str | None]:
            said = parse_object(raw)
            found = None if broken(said) else rules.read_rewrites(said, len(asked))
            return (found, None) if found is not None else (None, "invalid")

        try:
            res = await self._ask.ask(
                rules.rewrite_prompt(asked, self._limit), system=self._system, check=check
            )
        except Exception as exc:  # noqa: BLE001 — 다시 쓰지 못한 글은 뺀다
            logger.warning("periodical.rewrite_failed kind=%s", type(exc).__name__)
            return blank
        return [*(res.value or blank[: len(asked)]), *blank[len(asked) :]]
