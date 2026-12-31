"""연구 칸 — 검색어, 네 자료원에서 찾기, 관련성 판정, 고른 것의 글 (ADR 0152).

싣는 것은 담당자가 고른 것뿐이다. AI 는 까닭을 적고, 고른 뒤에 초록만으로 글을 쓴다. 초록에 없는 수·
이름·방법이 든 문장은 `periodical_text` 와 `periodical_research` 의 검사가 버린다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.ports.llm import LLMPort
from rra.application.ports.periodical_studies import Place, StudySourcePort, Told
from rra.application.ports.periodical_writer import CostCapReached, Spending, WriterFailed
from rra.domain.models.periodical import NewsItem, Period
from rra.domain.models.periodical_content import FieldPage, Research, Sentence, WeeklyContent
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_studies import (
    Candidate,
    Seat,
    SeatFailure,
    Span,
    StudyFind,
    StudyQuery,
)
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_research as research
from rra.domain.rules import periodical_seats as rules
from rra.domain.rules import periodical_text as texts

logger = logging.getLogger("rra.periodical")

UNTOLD = "{id}: 빠졌다. 제목과 두 문장을 쓴다."
WRONG = "{id}: “{said}” — {why}"
NOT_THERE = "초록으로 확인되지 않는다. 초록에 있는 내용과 수만 쓴다."
LONG = "{id}: {what}이 {n}자다. {most}자까지로 줄인다."
SLACK = 1.25


@dataclass(frozen=True)
class StudyVoices:
    """부를 모델과 지시문."""

    judge: LLMPort | None  # 검색어와 관련성
    write: LLMPort | None
    queries_prompt: str
    judge_prompt: str
    tell_prompt: str


class StudyEditor:
    """`StudyEditorPort` 의 연구 칸 쪽."""

    def __init__(
        self,
        sources: Sequence[StudySourcePort],
        voices: StudyVoices,
        ask: Callable[..., Awaitable[Any]],
        cfg: PeriodicalSettings,
    ):
        self._sources, self._voices, self._ask, self._cfg = tuple(sources), voices, ask, cfg

    # ── 검색어 ────────────────────────────────────────────
    async def queries(
        self, places: Sequence[Place], *, spending: Spending
    ) -> dict[str, StudyQuery]:
        if not places:
            return {}
        codes = {f"p{n}": p for n, p in enumerate(places, 1)}
        shown = "\n\n".join(prompts.main_news(c, p.title, p.body) for c, p in codes.items())

        def read(said: Mapping[str, Any]) -> dict[str, StudyQuery] | None:
            rows = said.get("places")
            got = {
                codes[str(r.get("id"))].slot: rules.query_from(r)
                for r in (rows if isinstance(rows, list) else [])
                if isinstance(r, Mapping) and str(r.get("id")) in codes
            }
            return got or None

        v = self._voices
        prompt = f"[대표 소식 {len(places)}건]\n{shown}"
        return await self._ask(v.judge, v.queries_prompt, prompt, read, spending)

    # ── 찾고 가리기 ───────────────────────────────────────
    async def look(
        self,
        place: Place,
        query: StudyQuery,
        period: Period,
        *,
        taken: Collection[str],
        spending: Spending,
    ) -> Seat:
        seat = Seat(slot=place.slot, about=[i.id for i in place.items][:10], query=query)
        if not (query.ko or query.en):
            return seat
        span = rules.span(period)
        got = await asyncio.gather(*(self._from(s, query, span) for s in self._sources))
        found = [r for g in got for r in g.rows]
        rows, out = rules.to_judge(found, period, taken, self._cfg)
        failed = [
            SeatFailure(source=s.id, label=s.label, reason=g.failed)
            for s, g in zip(self._sources, got, strict=True)
            if g.failed
        ]
        if rows:
            rows = await self._judged(place, rows, spending)
        return seat.model_copy(
            update={
                "candidates": rules.offered(rows, period, taken, self._cfg),
                "found": len(found),
                "left_out": out,
                "failed": failed,
            }
        )

    async def _from(self, source: StudySourcePort, query: StudyQuery, span: Span) -> StudyFind:
        try:
            async with asyncio.timeout(self._cfg.studies.seconds):
                return await source.find(query, span)
        except TimeoutError:
            return StudyFind(failed="timeout")
        except Exception as e:  # 한 자료원의 잘못이 다른 자료원을 막지 않게
            logger.warning("periodical.study_source source=%s kind=%s", source.id, type(e).__name__)
            return StudyFind(failed="bad_answer")

    async def _judged(
        self, place: Place, rows: Sequence[Candidate], spending: Spending
    ) -> list[Candidate]:
        """판정을 붙인 후보. 답을 받지 못한 것은 판정 없이 남아 뒤로 간다."""
        chars = self._cfg.studies.abstract_chars
        docs = {
            i.id: (i.title, i.url, f"{i.title}\n{place.texts.get(i.id) or i.summary}")
            for i in place.items
        }
        prompt = (
            f"[대표 소식]\n{prompts.main_news('main', place.title, place.body)}\n\n"
            f"{prompts.news_texts(place.items, place.texts, chars)}\n\n"
            f"[자료 {len(rows)}건]\n"
            + prompts.study_list([(c.id, c.item, c.text) for c in rows], chars)
        )
        known = {c.id for c in rows}

        def read(said: Mapping[str, Any]) -> dict[str, Any] | None:
            found = said.get("studies")
            got = {
                str(r.get("id")): rules.fit_from(r, docs)
                for r in (found if isinstance(found, list) else [])
                if isinstance(r, Mapping) and str(r.get("id")) in known
            }
            return got or None

        v = self._voices
        try:
            fits = await self._ask(v.judge, v.judge_prompt, prompt, read, spending)
        except CostCapReached:
            raise
        except WriterFailed:
            logger.warning("periodical.study_judge_failed")
            return list(rows)

        def judged(c: Candidate) -> Candidate:
            study = c.item.study
            if study is None or c.id not in fits:
                return c
            item = c.item.model_copy(update={"study": study.model_copy(update={"fit": fits[c.id]})})
            return c.model_copy(update={"item": item})

        return [judged(c) for c in rows]

    # ── 고른 것의 글 ──────────────────────────────────────
    async def tell(
        self,
        place: Place,
        topic: str,
        chosen: Sequence[Candidate],
        period: Period,
        *,
        spending: Spending,
    ) -> Told:
        cfg, own = self._cfg, self._cfg.studies
        rows = [
            (c.item.model_copy(update={"id": f"n{n}"}), c.text) for n, c in enumerate(chosen, 1)
        ]
        items = {i.id: i for i, _ in rows}
        read_texts = {i.id: t for i, t in rows}
        base = texts.ground(items.values(), cfg, read_texts)

        def read(said: Mapping[str, Any]) -> dict[str, _Written] | None:
            found = said.get("studies")
            got = {}
            for r in found if isinstance(found, list) else []:
                if isinstance(r, Mapping) and (item := items.get(str(r.get("id")))):
                    got[item.id] = self._written(r, item, read_texts[item.id])
            return got or None

        def look(got: dict[str, _Written]) -> list[str]:
            told = [UNTOLD.format(id=i) for i in items if i not in got]
            for i, w in got.items():
                told += self._wrong(w, base, period)
                for what, said, most in (
                    ("제목", w.title.text, own.title_chars),
                    ("글", " ".join(s.text for s in w.body), own.body_chars),
                ):
                    if len(said) > SLACK * most:
                        told.append(LONG.format(id=i, what=what, n=len(said), most=most))
            return told

        prompt = (
            f"[길이] 제목 {own.title_chars}자까지, 글은 합쳐 {own.body_chars}자까지, "
            f"한 문장 {cfg.text.sentence_chars}자까지\n"
            f"[대표 소식]\n{prompts.main_news('main', place.title, place.body)}\n\n"
            f"[자료 {len(rows)}건]\n"
            + prompts.study_list([(i.id, i, t) for i, t in rows], own.abstract_chars)
        )
        v = self._voices
        got = await self._ask(v.write, v.tell_prompt, prompt, read, spending, look)
        done = {i: w for i in items if (w := self._sound(got.get(i), base, period))}
        box = Research(
            topic=topic[:30],
            entries=list(rules.entries((w.item, w.title, w.body) for w in done.values())),
        )
        dropped = [i.title for i, _ in rows if i.id not in done]
        return Told(box, [w.item for w in done.values()], dropped)

    def _written(self, row: Mapping[str, Any], item: NewsItem, text: str) -> _Written:
        body = row.get("body")
        rows = [body] if isinstance(body, str) else body if isinstance(body, list) else []

        def said(x: Any) -> Sentence:
            value = x if isinstance(x, str) else ""
            return Sentence(text=" ".join(value.split())[:600], sources=[item.id])

        return _Written(
            rules.method_from(row, item, text),
            said(row.get("title")),
            [s for x in rows[:3] if (s := said(x)).text],
        )

    def _wrong(self, w: _Written, base: texts.Ground, period: Period) -> list[str]:
        out = []
        for s in (w.title, *w.body):
            if why := self._why(s, w, base, period):
                out.append(WRONG.format(id=w.item.id, said=s.text, why=why))
        return out

    def _why(self, s: Sentence, w: _Written, base: texts.Ground, period: Period) -> str:
        """이 문장을 실을 수 없는 까닭."""
        if not s.text or texts.ai_reason(s.text, s.sources, base, self._cfg.text.sentence_chars):
            return NOT_THERE
        study = w.item.study
        return next(iter(research.claims(study, s.text, period.end)), "") if study else NOT_THERE

    def _sound(self, w: _Written | None, base: texts.Ground, period: Period) -> _Written | None:
        """검사에 남는 글. 제목이나 글이 남지 않으면 싣지 않는다."""
        if w is None or self._why(w.title, w, base, period):
            return None
        body = [s for s in w.body if not self._why(s, w, base, period)]
        entry = next(rules.entries([(w.item, w.title, body)]))
        page = FieldPage(field="x", research=Research(entries=[entry]))
        done, _ = texts.checked(WeeklyContent(field_pages=[page]), base, self._cfg)
        box = done.field_pages[0].research if done.field_pages else None
        if box is None or not box.entries:
            return None
        kept = box.entries[0]
        return _Written(w.item, kept.title, kept.body) if kept.title.text and kept.body else None


@dataclass(frozen=True)
class _Written:
    item: NewsItem  # 확인된 연구 방법까지 적은 자료
    title: Sentence
    body: Sequence[Sentence]
