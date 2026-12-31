"""시사점 후보 쓰기 (ADR 0152) — 이 호에 실린 문장을 둘씩 묶어 뜻을 적는다.

AI 는 문장의 번호만 고른다. 사실의 글은 호에서 옮기므로 지어낼 수 없다. 제목과 해석은 이름·주장·수를
묶은 사실과 견주어 어긋나면 그 후보를 버린다.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from rra.application.ports.llm import LLMPort
from rra.application.ports.periodical_writer import Spending
from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_content import Implication
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_studies import Implied, ImpliedChoice
from rra.domain.rules import periodical_implied as rules
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_proper import in_full

FEW = "후보가 {n}개뿐이다. {most}개를 채운다. 근거가 모자라면 그대로 둔다."
WRONG = "후보 {n}: {why}"
NOT_THERE = "제목이나 해석에 고른 사실에 없는 이름·말한 이·주장이 있다. 사실에 있는 것만 쓴다."
LONG = "{what}이 {n}자다. {most}자까지로 줄인다."
SLACK = 1.25


class ImplyMeaning:
    """`ImplierPort`."""

    def __init__(
        self,
        llm: LLMPort | None,
        prompt: str,
        ask: Callable[..., Awaitable[Any]],
        cfg: PeriodicalSettings,
    ):
        self._llm, self._prompt, self._ask, self._cfg = llm, prompt, ask, cfg

    async def imply(self, issue: Issue, *, spending: Spending) -> Implied:
        own, known = self._cfg.studies, rules.lines(issue.content)
        if len(known) < rules.FACTS:
            return Implied()
        said_of: dict[str, str] = {}  # 소식 → 이 호가 그 소식을 두고 쓴 문장들
        for x in known.values():
            for i in x.sources:
                said_of[i] = f"{said_of.get(i, '')}\n{x.text}"
        base = texts.ground(issue.known.values(), self._cfg, said_of)

        def why(row: Implication) -> list[str]:
            out = list(rules.wrong(row))
            sources, most = rules.sources_of(row), 2 * self._cfg.text.sentence_chars
            said = (row.title, row.reading)
            if not out and any(texts.ai_reason(t, sources, base, most) for t in said):
                out.append(NOT_THERE)
            for what, t, limit in (
                ("제목", row.title, own.implied_title_chars),
                ("해석", row.reading, own.implied_reading_chars),
            ):
                if len(t) > SLACK * limit:
                    out.append(LONG.format(what=what, n=len(t), most=limit))
            return out

        def read(said: Mapping[str, Any]) -> Implied | None:
            rows = said.get("rows")
            got: list[ImpliedChoice] = [
                rules.row_from(r, known, n)
                for n, r in enumerate(rows if isinstance(rows, list) else [], 1)
                if isinstance(r, Mapping) and n <= 8
            ]
            heads = {k: self._head(said.get(k), base) for k in ("lead", "point")}
            return in_full(Implied(**heads, rows=got), self._cfg.proper_names) if got else None

        def look(got: Implied) -> list[str]:
            told = [WRONG.format(n=n, why=w) for n, c in enumerate(got.rows, 1) for w in why(c.row)]
            if len(got.rows) < own.implied:
                told.append(FEW.format(n=len(got.rows), most=own.implied))
            return told

        prompt = (
            f"[길이] 후보 {own.implied}개, 제목 {own.implied_title_chars}자까지, "
            f"해석은 두 문장 합쳐 {own.implied_reading_chars}자까지\n"
            f"[이 호의 문장 {len(known)}개]\n"
            + prompts.said_list({k: (x.text, x.sources) for k, x in known.items()}, issue.known)
        )
        got = await self._ask(self._llm, self._prompt, prompt, read, spending, look)
        good = [c for c in got.rows if not why(c.row)]
        return got.model_copy(update={"rows": rules.distinct(good, own.implied)})

    def _head(self, value: Any, base: texts.Ground) -> str:
        """첫 문장 — 수와 할 일이 없고, 이름은 이 호의 자료에 있는 것만."""
        text = " ".join(value.split()) if isinstance(value, str) else ""
        most = self._cfg.text.sentence_chars
        sound = (
            text and rules.lead_ok(text) and not texts.ai_reason(text, [*base.items], base, most)
        )
        return text if sound else ""
