"""쓴 글을 자료와 견주고, 다르면 한 번 다시 쓰고, 그래도 다르면 뺀다 (ADR 0147).

묶음마다 앱이 뜻을 바꾼 글 하나를 끼워, 그것도 같다고 하면 그 묶음은 "견주지 못함" 으로 둔다.
AI 를 부르기 전에 비용 상한을 보고, 끝나면 — 취소되어도 — 든 비용을 더한다. 상한에 닿거나 답이
없으면 그 글은 "견주지 못함" 이고 글은 남는다. 로그에는 건수만 적는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.application.ports.periodical_compare import PeriodicalComparePort
from rra.application.ports.periodical_rewrite import PeriodicalRewritePort
from rra.application.ports.periodical_writer import CostCapReached, Spending
from rra.domain.models.periodical import Compared, NewsItem
from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_compare as rules
from rra.domain.rules import periodical_compare_pack as packing
from rra.domain.rules import periodical_text as texts

logger = logging.getLogger("rra.periodical")
ROUNDS = 3  # 뺀 글의 뒤 글을 다시 묻는 번수


@dataclass(frozen=True)
class Written:
    content: Content
    results: Mapping[str, Compared]
    rewritten: int = 0
    dropped: list[str] = field(default_factory=list)  # 뺀 글의 자리


@dataclass
class Counts:
    """지금까지의 건수 — 측정 도구가 읽는다. 글은 담지 않는다."""

    asked: int = 0
    different: int = 0
    unknown: int = 0
    packs: int = 0
    distrusted: int = 0  # 끼운 글을 알아채지 못한 묶음
    rewritten: int = 0
    dropped: int = 0
    usd: float = 0.0


class PeriodicalComparer:
    def __init__(
        self,
        compare: PeriodicalComparePort,
        rewriter: PeriodicalRewritePort,
        meter: LLMCostMeterPort | None,
        cfg: PeriodicalSettings,
    ):
        self._compare, self._rewriter, self._meter, self._cfg = compare, rewriter, meter, cfg
        self.counts = Counts()

    @contextmanager
    def _paid(self, spending: Spending) -> Iterator[None]:
        spending.check()
        if self._meter is None:  # 값을 모르는 호출로 센다
            try:
                yield
            finally:
                spending.add(None)
            return
        with self._meter.measure() as tally:
            try:
                yield
            finally:
                spending.add(tally.usd)
                spending.estimated += tally.estimated
                self.counts.usd += tally.usd

    async def _answers(
        self, found: Sequence[rules.Question], base: texts.Ground, spending: Spending
    ) -> dict[str, Sequence | None]:
        packs = packing.packs(found, base, self._cfg.compare)
        try:
            with self._paid(spending):
                got = await asyncio.gather(*(self._compare.compare(p.items) for p in packs))
        except CostCapReached:
            logger.warning("periodical.compare_cost_cap n=%d", len(found))
            return {}
        missed = sum(not p.caught(g) for p, g in zip(packs, got, strict=True))
        if missed:
            logger.warning("periodical.compare_distrusted packs=%d of=%d", missed, len(packs))
        self.counts.packs += len(packs)
        self.counts.distrusted += missed
        return {k: v for p, g in zip(packs, got, strict=True) for k, v in p.read(g).items()}

    async def ask(
        self, found: Sequence[rules.Question], base: texts.Ground, spending: Spending
    ) -> dict[str, Compared]:
        """{지문: 결과} — 물은 것마다 하나. 답을 받지 못한 것은 '견주지 못함'."""
        found = list({q.key: q for q in found}.values())
        if not found:
            return {}
        got = await self._answers(found, base, spending)
        out = {q.key: rules.result(q.key, got.get(q.key)) for q in found}
        states = [r.state for r in out.values()]
        unknown, different = states.count("unknown"), states.count("different")
        self.counts.asked += len(out)
        self.counts.unknown += unknown
        self.counts.different += different
        logger.info(
            "periodical.compared n=%d unknown=%d different=%d", len(out), unknown, different
        )
        return out

    async def _again(self, faults: Sequence[rules.Fault], spending: Spending) -> list[str]:
        try:
            with self._paid(spending):
                return await self._rewriter.rewrite(faults)
        except CostCapReached:
            return [""] * len(faults)

    async def written(self, content: Content, base: texts.Ground, spending: Spending) -> Written:
        """막 쓴 내용. `base` 에는 다시 읽은 자료의 글이 있다."""
        results = await self.ask(rules.questions(content, base), base, spending)
        content, rewritten, lost = await self._rewrite(content, base, results, spending)
        for _ in range(ROUNDS):  # 글을 빼면 그 뒤 글의 앞이 달라져 다시 묻는다
            new = [q for q in rules.questions(content, base) if q.key not in results]
            results |= await self.ask(new, base, spending)
            wrong = [
                q for q in rules.questions(content, base) if results[q.key].state == "different"
            ]
            if not wrong:
                break
            gone = rules.replaced(content, base, dict.fromkeys((q.key for q in wrong), ""))
            content, _ = texts.checked(gone, base, self._cfg)  # 빈 칸을 없앤다
            lost += [q.slot for q in wrong]
        self.counts.dropped += len(lost)
        return Written(content, results, rewritten, lost)

    def _faults(
        self,
        wrong: Sequence[rules.Question],
        base: texts.Ground,
        results: Mapping[str, Compared],
    ) -> list[rules.Fault]:
        _, said = packing.fitted(wrong, base, self._cfg.compare, 1)
        return [
            rules.Fault(
                q.text, tuple(said[i] for i in q.sources), q.before, tuple(results[q.key].found)
            )
            for q in wrong
        ]

    async def _rewrite(
        self,
        content: Content,
        base: texts.Ground,
        results: Mapping[str, Compared],
        spending: Spending,
    ) -> tuple[Content, int, list[str]]:
        wrong = {
            q.key: q
            for q in rules.questions(content, base)
            if q.fixable and results[q.key].state == "different"
        }
        if not wrong:
            return content, 0, []
        said = await self._again(self._faults(list(wrong.values()), base, results), spending)
        # 받지 못한 글은 그대로 두었다가 마지막에 뺀다 — 여기서 빼면 어느 칸인지 알릴 수 없다
        new = {k: t for k, t in zip(wrong, said, strict=True) if t}
        if not new:
            return content, 0, []
        # 새 글도 AI 가 쓴 것이라 출처에 없는 수와 이름을 다시 본다
        done, lost = texts.checked(rules.replaced(content, base, new), base, self._cfg)
        self.counts.rewritten += len(new)
        return done, len(new), [slot for slot, _ in lost]

    async def summaries(
        self, items: Sequence[NewsItem], read: Mapping[str, str], spending: Spending
    ) -> dict[str, tuple[str, str]]:
        """{소식: (남길 요약, 상태)} — 요약을 막 읽은 본문과 견준다. 다르면 한 번 다시 쓰고, 그래도
        다르면 비운다. 본문이나 요약이 없는 소식은 넣지 않는다."""
        cfg = self._cfg
        now = {i.id: i for i in items if i.summary and read.get(i.id, "").strip()}
        base = texts.ground(now.values(), cfg, read)
        out: dict[str, tuple[str, str]] = {}
        left = rules.summary_questions(now.values())
        for last in (False, True):
            results = await self.ask(left, base, spending)
            wrong = [q for q in left if results[q.key].state == "different"]
            out |= {q.sources[0]: (q.text, results[q.key].state) for q in left}
            if not wrong or last:
                break
            fixed = []
            said = await self._again(self._faults(wrong, base, results), spending)
            for q, text in zip(wrong, said, strict=True):
                item = now[q.sources[0]]
                text = texts.summary_or_blank(
                    text,
                    item.title,
                    item.outlet,
                    read[item.id],
                    2 * cfg.text.sentence_chars,
                    cfg.text.copied_chars,
                )
                fixed += [item.model_copy(update={"summary": text})] if text else []
            self.counts.rewritten += len(fixed)
            left = rules.summary_questions(fixed)
        return {i: ("", s) if s == "different" else (t, s) for i, (t, s) in out.items()}
