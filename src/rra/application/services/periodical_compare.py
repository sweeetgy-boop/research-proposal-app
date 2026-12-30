"""쓴 글을 자료와 견주고, 다르면 한 번 다시 쓰고, 그래도 다르면 뺀다 (ADR 0147).

AI 를 부르기 전에 비용 상한을 보고, 끝나면 — 취소되어도 — 든 비용을 더한다. 상한에 닿거나 답이
없으면 그 글은 "견주지 못함" 이고 글은 남는다. 로그에는 건수만 적는다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.application.ports.periodical_rewrite import PeriodicalRewritePort
from rra.application.ports.periodical_writer import CostCapReached, Spending
from rra.application.ports.sentence_compare import SentenceComparePort
from rra.domain.models.periodical import Compared, FoundItem
from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_compare as rules
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.report_compare import Item

logger = logging.getLogger("rra.periodical")


@dataclass(frozen=True)
class Written:
    content: Content
    results: Mapping[str, Compared]
    rewritten: int = 0
    dropped: list[str] = field(default_factory=list)  # 뺀 글의 자리


class PeriodicalComparer:
    def __init__(
        self,
        compare: SentenceComparePort,
        rewriter: PeriodicalRewritePort,
        meter: LLMCostMeterPort | None,
        cfg: PeriodicalSettings,
    ):
        self._compare, self._rewriter, self._meter, self._cfg = compare, rewriter, meter, cfg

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

    async def _asked(self, items: Sequence[Item], spending: Spending) -> Mapping[int, Sequence]:
        if not items:
            return {}
        try:
            with self._paid(spending):
                return await self._compare.compare(items)
        except CostCapReached:
            logger.warning("periodical.compare_cost_cap n=%d", len(items))
            return {}

    async def ask(
        self, found: Sequence[rules.Question], base: texts.Ground, spending: Spending
    ) -> dict[str, Compared]:
        """{지문: 결과} — 물은 것마다 하나. 답을 받지 못한 것은 '견주지 못함'."""
        found = list({q.key: q for q in found}.values())
        limit = self._cfg.compare.source_chars
        got = await self._asked([rules.asked_item(q, base, limit) for q in found], spending)
        out = {q.key: rules.result(q.key, got.get(n)) for n, q in enumerate(found)}
        unknown = sum(r.state == "unknown" for r in out.values())
        logger.info("periodical.compared n=%d unknown=%d", len(out), unknown)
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
        new = [q for q in rules.questions(content, base) if q.key not in results]
        if new:
            results |= await self.ask(new, base, spending)
        wrong = [q for q in rules.questions(content, base) if results[q.key].state == "different"]
        if wrong:
            gone = rules.replaced(content, base, dict.fromkeys((q.key for q in wrong), ""))
            content, _ = texts.checked(gone, base, self._cfg)  # 빈 칸을 없앤다
        return Written(content, results, rewritten, [*lost, *(q.slot for q in wrong)])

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
        limit = self._cfg.compare.source_chars
        faults = [
            rules.Fault(
                q.text,
                rules.evidence(q.sources, base, limit),
                q.before,
                tuple(results[q.key].found),
            )
            for q in wrong.values()
        ]
        said = await self._again(faults, spending)
        # 받지 못한 글은 그대로 두었다가 마지막에 뺀다 — 여기서 빼면 어느 칸인지 알릴 수 없다
        new = {k: t for k, t in zip(wrong, said, strict=True) if t}
        if not new:
            return content, 0, []
        # 새 글도 AI 가 쓴 것이라 출처에 없는 수와 이름을 다시 본다
        done, lost = texts.checked(rules.replaced(content, base, new), base, self._cfg)
        return done, len(new), [slot for slot, _ in lost]

    async def summary(self, item: FoundItem, summary: str, spending: Spending) -> tuple[str, str]:
        """직접 넣는 기사의 요약을 본문과 견준다 — (남길 요약, 상태). 다르면 한 번 다시 쓰고, 그래도
        다르면 비운다."""
        cfg = self._cfg
        said = rules.found_evidence(item, cfg.compare.source_chars)
        state = "different"
        for last in (False, True):
            got = await self._asked([Item(summary, said)], spending)
            done = rules.result(rules.summary_key(summary), got.get(0))
            state = done.state
            if state != "different" or last:
                break
            fault = rules.Fault(summary, said, "", tuple(done.found))
            summary = texts.summary_or_blank(
                (await self._again([fault], spending))[0],
                item.title,
                item.outlet,
                item.text,
                2 * cfg.text.sentence_chars,
                cfg.text.copied_chars,
            )
            if not summary:
                break
        return ("", "different") if state == "different" else (summary, state)
