"""정기 보고서의 글쓰기 (ADR 0147) — `PeriodicalWriterPort` 의 구현.

- 외부 AI 만 쓴다. 로컬 모델이 대신하지 않는다: 실패는 `WriterFailed` 로 알린다.
- 부를 때마다(형식이 틀려 다시 묻는 때도) 먼저 비용 상한을 보고, 끝나면 — 실패하거나 취소되어도 —
  든 비용을 더한다.
- 출처·수·이름의 검사는 `rules/periodical_text` 한 곳이고, 버리는 일은 부르는 쪽
  (`periodical_desk`)이 한다. 여기서는 같은 검사로 예비 후보의 차례만 정한다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from rra.application.ports import LLMPort
from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.application.ports.periodical_writer import (
    ItemSummary,
    Spending,
    WriteRequest,
    WriterFailed,
)
from rra.application.usecases.argon_first import call_failure
from rra.domain.models.periodical import CoverTopic, FoundItem, MonthPlan, NewsItem, Period
from rra.domain.models.periodical_content import (
    Content,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_settings import Palette, PeriodicalSettings
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.llm_output import parse_object

logger = logging.getLogger("rra.periodical")
T = TypeVar("T")

NOT_CONNECTED = "글을 쓰는 AI 에 연결되지 않습니다. 관리자에게 알려 주십시오."
BAD_ANSWER = "AI 의 답을 읽지 못했습니다. 다시 눌러 주십시오."
FAILED = "AI 의 답을 받지 못했습니다. 잠시 뒤 다시 눌러 주십시오."
WHY = {
    "budget": "오늘 쓸 수 있는 AI 호출을 모두 썼습니다. 내일 다시 눌러 주십시오.",
    "rate_limit": "AI 의 호출 한도에 닿았습니다. 잠시 뒤 다시 눌러 주십시오.",
    "timeout": "AI 의 답이 늦어 멈췄습니다. 잠시 뒤 다시 눌러 주십시오.",
}
NOTHING = "글의 바탕이 될 소식이 없습니다. 소식을 골라 주십시오."
MONTHLY_LATER = "월간호의 글쓰기는 아직 준비 중입니다."
AGAIN = "[형식 교정] 직전 답은 형식이 틀렸습니다. 설명 없이 지시한 JSON 객체 하나만 내십시오."


@dataclass(frozen=True)
class WriterVoices:
    """부르는 AI 와 지시문. 연결되지 않은 AI 는 None."""

    summary: LLMPort | None
    write: LLMPort | None
    choose: LLMPort | None
    summary_prompt: str
    weekly_prompt: str
    lead_prompt: str
    topics_prompt: str
    plan_prompt: str


class WritePeriodical:
    def __init__(self, voices: WriterVoices, meter: LLMCostMeterPort, cfg: PeriodicalSettings):
        self._voices, self._meter, self._cfg = voices, meter, cfg

    async def summarize(
        self, items: Sequence[FoundItem], *, spending: Spending
    ) -> list[ItemSummary | None]:
        if not items:
            return []
        cfg, v = self._cfg, self._voices
        prompt = (
            f"[분야] {prompts.field_list(cfg)}\n"
            f"[조건 말] {prompts.condition_list(cfg)}\n"
            f"[요약의 길이] 한 문장 {cfg.text.sentence_chars}자까지, 두 문장까지\n\n"
            f"[자료 {len(items)}건]\n{prompts.found_list(items, cfg.ai.summary_chars)}"
        )

        def read(said: Mapping[str, Any]) -> list[tuple[str, str, bool] | None] | None:
            got = answers.summaries(said.get("items"), len(items))
            return got if any(got) else None

        got = await self._ask(v.summary, v.summary_prompt, prompt, read, spending)
        return [None if x is None else ItemSummary(*x) for x in got]

    async def plan(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        highlights: int,
        topics: int,
        spending: Spending,
    ) -> MonthPlan:
        spare = self._cfg.ai.spares
        head = f"[고를 수] 핵심 {highlights + spare}개, 심층 주제 {topics + spare}개"

        def read(said: Mapping[str, Any]) -> MonthPlan | None:
            plan = MonthPlan(
                highlights=answers.suggestions(said.get("highlights"), "h"),
                topics=answers.suggestions(said.get("topics"), "d"),
            )
            return plan if plan.highlights and plan.topics else None

        return await self._choose(self._voices.plan_prompt, head, period, items, read, spending)

    async def topics(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        n: int,
        palettes: Sequence[Palette],
        spending: Spending,
    ) -> list[CoverTopic]:
        text = self._cfg.text
        head = (
            f"[고를 수] {n + self._cfg.ai.spares}개\n"
            f"[길이] 제목 {self._cfg.cover_title_chars(period.kind)}자까지(빈칸 포함), "
            f"부제 {text.cover_subtitle_chars}자까지\n"
            f"[색 묶음] {prompts.palette_list(palettes)}"
        )

        def read(said: Mapping[str, Any]) -> list[CoverTopic] | None:
            return answers.cover_topics(said.get("topics")) or None

        return await self._choose(self._voices.topics_prompt, head, period, items, read, spending)

    async def write(self, request: WriteRequest, *, spending: Spending) -> Content:
        if request.period.kind == "monthly":
            raise WriterFailed(MONTHLY_LATER)
        items = {i.id: i for i in request.items}
        if not items:
            raise WriterFailed(NOTHING)
        base = texts.ground(request.items, self._cfg, request.texts)
        highlights, rows, chosen = await self._page(request, items, base, spending)
        lead = items[chosen]
        article = await self._lead(request, lead, items, base, spending)
        return WeeklyContent(
            highlights=highlights,
            lead=article,
            news=[
                (rows.get(i.id) or _as_summarized(i)).model_copy(update={"id": f"r{n}"})
                for n, i in enumerate((i for i in request.items if i is not lead), 1)
            ],
        )

    async def _page(
        self,
        request: WriteRequest,
        items: Mapping[str, NewsItem],
        base: texts.Ground,
        spending: Spending,
    ) -> tuple[list[Highlight], dict[str, NewsRow], str]:
        """'한눈에' 의 후보와 소식 줄, 핵심 기사가 될 소식."""
        cfg = self._cfg
        lead = request.lead if request.lead in items else ""
        prompt = (
            f"[호] {periods.label(request.period)}\n"
            f"[조건 말] {prompts.condition_list(cfg)}\n"
            f"[한눈에] {cfg.weekly.highlights + cfg.ai.spares}개\n"
            f"[길이] 한 문장 {cfg.text.sentence_chars}자까지, 낱말 {cfg.text.word_chars}자까지\n"
            f"[핵심 기사] {f'{lead} 로 정했다' if lead else '하나를 고른다'}\n\n"
            f"[소식]\n{prompts.item_list(request.items, cfg, request.texts)}"
        )

        def read(
            said: Mapping[str, Any],
        ) -> tuple[list[Highlight], dict[str, NewsRow], str] | None:
            found = answers.highlights(said.get("highlights"), items)
            if not found:
                return None
            picked = next((i for i in answers.ids(said.get("lead")) if i in items), "")
            chosen = lead or picked or found[0].title.sources[0]
            rows = answers.news(said.get("news"), items)
            return found, rows, chosen if chosen in items else next(iter(items))

        v = self._voices
        found, rows, chosen = await self._ask(v.write, v.weekly_prompt, prompt, read, spending)
        # 검사에 그대로 남는 것을 앞으로 — 뒤의 예비 후보가 빈자리를 채운다
        kept, _ = texts.checked(WeeklyContent(highlights=found), base, cfg)
        whole = {h.id for h in kept.highlights if h.title.text and h.body}
        return sorted(found, key=lambda h: h.id not in whole), rows, chosen

    async def _lead(
        self,
        request: WriteRequest,
        lead: NewsItem,
        items: Mapping[str, NewsItem],
        base: texts.Ground,
        spending: Spending,
    ) -> LeadArticle:
        cfg = self._cfg
        shown = prompts.item_list(request.items, cfg, request.texts, full=(lead.id,))
        prompt = (
            f"[핵심 기사의 소식] {lead.id}\n"
            f"[조건 말] {prompts.condition_list(cfg)}\n"
            f"[길이] 한 문장 {cfg.text.sentence_chars}자까지, 낱말 {cfg.text.word_chars}자까지\n"
            f"[도해의 틀]\n{prompts.frames(cfg)}\n\n"
            f"[소식]\n{shown}"
        )

        def read(said: Mapping[str, Any]) -> LeadArticle | None:
            found = answers.lead(said, lead, items)
            if not found.title.text or not found.body:
                return None
            drawn = answers.diagrams(said.get("diagrams"), items)
            fits = (d for d in drawn if texts.diagram_problem(d, base, cfg, "") is None)
            return found.model_copy(update={"diagram": next(fits, None)})

        v = self._voices
        return await self._ask(v.write, v.lead_prompt, prompt, read, spending)

    async def _choose(
        self,
        system: str,
        head: str,
        period: Period,
        items: Sequence[NewsItem],
        read: Callable[[Mapping[str, Any]], T | None],
        spending: Spending,
    ) -> T:
        if not items:
            raise WriterFailed(NOTHING)
        shown = prompts.item_list(items, self._cfg)
        prompt = (
            f"[호] {periods.label(period)}\n{head}\n"
            f"[조건 말] {prompts.condition_list(self._cfg)}\n\n[소식]\n{shown}"
        )
        return await self._ask(self._voices.choose, system, prompt, read, spending)

    async def _ask(
        self,
        llm: LLMPort | None,
        system: str,
        prompt: str,
        read: Callable[[Mapping[str, Any]], T | None],
        spending: Spending,
    ) -> T:
        """`read` 가 None 을 내면(형식이 틀렸다) 한 번만 다시 묻는다."""
        if llm is None:
            raise WriterFailed(NOT_CONNECTED)
        for text in (prompt, f"{prompt}\n\n{AGAIN}"):
            spending.check()
            said = parse_object(await self._send(llm, system, text, spending))
            value = read(said) if said is not None else None
            if value is not None:
                return value
        logger.warning("periodical.bad_answer")
        raise WriterFailed(BAD_ANSWER)

    async def _send(self, llm: LLMPort, system: str, prompt: str, spending: Spending) -> str:
        with self._meter.measure() as tally:
            try:
                return await llm.complete(prompt, system=system, json_mode=True)
            except Exception as exc:  # 까닭의 갈래만 남긴다 — 예외의 글에 자료가 섞일 수 있다
                reason = call_failure(exc)
                logger.warning("periodical.ai reason=%s kind=%s", reason, type(exc).__name__)
                raise WriterFailed(WHY.get(reason, FAILED)) from None
            finally:
                spending.add(tally.usd)
                spending.estimated += tally.estimated


def _as_summarized(item: NewsItem) -> NewsRow:
    """AI 가 빠뜨린 소식 — 저장된 제목과 요약으로."""
    parts = [p.strip() for p in item.summary.replace(". ", ".\n").split("\n")]
    return NewsRow(
        id="r1",
        lane=item.lane,
        field=item.field,
        title=Sentence(text=item.title, sources=[item.id]),
        body=[Sentence(text=p, sources=[item.id]) for p in parts if p][:10],
    )
