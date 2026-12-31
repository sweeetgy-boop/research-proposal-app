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
    AiLimitReached,
    CostCapReached,
    ItemSummary,
    Spending,
    WriteRequest,
    WriterFailed,
)
from rra.application.usecases.argon_first import call_failure
from rra.application.usecases.write_fields import FieldWriter
from rra.domain.models.periodical import (
    Cover,
    CoverTopic,
    FoundItem,
    MonthPlan,
    NewsItem,
    Period,
)
from rra.domain.models.periodical_content import (
    AiProposal,
    Content,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_settings import FieldSpec, Palette, PeriodicalSettings
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_choice as choice
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_month_size as sizes
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_plans as plans
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_relations as relations
from rra.domain.rules import periodical_spans as spans
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.llm_output import parse_object
from rra.domain.rules.periodical_proper import in_full
from rra.domain.rules.trust import escape_untrusted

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
SAFER = (
    "\n\n[다시] 직전 요약은 자료와 견주는 검사에서 버려졌다. "
    "자료마다 가장 확실한 사실 **한 문장**만 쓴다. "
    "수는 하나까지, 자료의 글자 그대로. 법·규정·계획·대책의 이름과 회사 이름은 빼고 무엇을 "
    "하는지만 말한다."
)
SHORTER = "\n[다시] 직전 답의 제목은 길거나 소식에 없는 말이 있어 버려졌다. 더 짧고 쉽게 쓴다."
MISSED = "[다시] 직전 답에 아래 문제가 있었다. 그 글에 빠진 말을 넣어 전체를 다시 쓴다."
NO_DRAWING = "쓸 수 있는 도해가 없었다. 자료에 있는 짧은 말로만, 이름을 지어내지 말고 다시 만든다."
NO_NEWS = "[분야별 소식] 따로 쓴다 — news 는 빈 목록으로 둔다\n"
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
    field_prompt: str = ""


class WritePeriodical:
    def __init__(self, voices: WriterVoices, meter: LLMCostMeterPort, cfg: PeriodicalSettings):
        self._voices, self._meter, self._cfg = voices, meter, cfg
        self._fields = FieldWriter(cfg, self._ask_field, self._row, self._left_out)

    async def _ask_field(self, prompt, read, spending, look):
        v = self._voices
        return await self._ask(v.write, v.field_prompt, prompt, read, spending, look)

    async def ask(self, llm, system, prompt, read, spending, look=None):
        """묻고, 형식이 틀리거나 빠진 것이 있으면 한 번 더 묻는다 — 연구 후보도 이 길을 쓴다."""
        return await self._ask(llm, system, prompt, read, spending, look)

    async def summarize(
        self,
        items: Sequence[FoundItem],
        *,
        spending: Spending,
        fields: Sequence[FieldSpec] = (),
    ) -> list[ItemSummary | None]:
        """검사에 걸려 비게 된 것은 한 번만 더 부탁한다 — 큰 소식이 요약이 없어 빠지지 않게."""
        out = await self._summaries(items, spending, fields=fields)
        blank = [n for n, x in enumerate(out) if (x is None or not x.summary) and items[n].text]
        if not blank or not any(out):
            return out
        try:
            again = await self._summaries([items[n] for n in blank], spending, SAFER, fields)
        except CostCapReached:
            raise
        except WriterFailed:
            return out
        return [
            (dict(zip(blank, again, strict=True)).get(n) or x) if n in blank else x
            for n, x in enumerate(out)
        ]

    async def _summaries(
        self,
        items: Sequence[FoundItem],
        spending: Spending,
        more: str = "",
        fields: Sequence[FieldSpec] = (),
    ) -> list[ItemSummary | None]:
        if not items:
            return []
        cfg, v = self._cfg, self._voices
        prompt = (
            f"[분야] {prompts.field_list(fields or cfg.fields)}\n"
            f"[조건 말] {prompts.condition_list(cfg)}\n"
            f"[요약의 길이] 한 문장 {cfg.text.sentence_chars}자까지, 두 문장까지\n\n"
            f"[자료 {len(items)}건]\n{prompts.found_list(items, cfg.ai.summary_chars)}{more}"
        )

        def read(said: Mapping[str, Any]) -> list[tuple[str, str, bool] | None] | None:
            got = answers.summaries(said.get("items"), len(items))
            return got if any(got) else None

        got = await self._ask(v.summary, v.summary_prompt, prompt, read, spending, mend=True)
        return [
            None if x is None else ItemSummary(self._sound(x[0], item), *x[1:])
            for x, item in zip(got, items, strict=True)
        ]

    def _sound(self, summary: str, item: FoundItem) -> str:
        """검사에 남는 앞 문장들 — 뒤 문장 하나 때문에 요약이 통째로 버려지지 않게."""
        limit, chars = 2 * self._cfg.text.sentence_chars, self._cfg.text.copied_chars
        kept = ""
        for part in summary.replace(". ", ".\n").split("\n"):
            more = f"{kept} {part.strip()}".strip()
            if not texts.summary_or_blank(more, item.title, item.outlet, item.text, limit, chars):
                break
            kept = more
        return kept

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
        if leads := sizes.leads_by_week(period, items):  # 달 전체를 한눈에 견주게
            rows = (f"- {n}주 {i.id}: {escape_untrusted(i.title)}" for n, i in leads)
            head += "\n[주마다의 핵심 소식]\n" + "\n".join(rows)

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
        cfg, text = self._cfg, self._cfg.text
        if not items:
            raise WriterFailed(NOTHING)
        first = items[0].id
        head = (
            f"[고를 수] {min(3 * len(items), 3 * n)}개 — 소식마다 셋씩, {first} 의 후보를 먼저\n"
            f"[길이] 제목 {self._cfg.cover_title_chars(period.kind)}자까지(빈칸 포함), "
            f"부제 {text.cover_subtitle_chars}자까지\n"
            f"[색 묶음] {prompts.palette_list(palettes)}"
        )

        def read(said: Mapping[str, Any]) -> list[CoverTopic] | None:
            return [
                in_full(t, self._cfg.proper_names) for t in answers.cover_topics(said.get("topics"))
            ] or None

        voice, base = self._voices.topics_prompt, texts.ground(items, cfg)

        async def ask(more: str) -> list[CoverTopic]:
            got = await self._choose(voice, head + more, period, items, read, spending)
            return [t for t in got if t.items and texts.usable_topics([t], base, cfg, period.kind)]

        good = await ask("")
        if not any(first in t.items for t in good):  # 핵심 기사의 후보가 모두 걸렸다 — 한 번만 더
            try:
                good = [*await ask(SHORTER), *good]
            except CostCapReached:
                raise
            except WriterFailed:
                logger.warning("periodical.topics_again_failed")
        # 검사에 남는 것 가운데 소식마다 하나씩, 핵심 기사의 것을 앞으로
        good.sort(key=lambda t: first not in t.items)
        out: list[CoverTopic] = []
        for t in good:
            if not any(set(t.items) & set(o.items) for o in out):
                out.append(t)
        return out[:n]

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
        if not (highlights and chosen in highlights[0].title.sources):
            highlights = [*self._from_article(article, base), *highlights]
        if request.fields:
            limit = self._cfg.text.highlight_chars
            page = WeeklyContent(
                highlights=[fit.short_highlight(h, limit) for h in highlights],
                lead=article.model_copy(update={"meaning": AiProposal(id="meaning")}),
            )
            pages = await self._fields.pages(request, base, page, spending)
            return page.model_copy(update={"field_pages": pages})
        shown = {s for h in highlights[: self._cfg.weekly.highlights] for s in h.title.sources}
        rest = [i for i in request.items if i is not lead and i.id not in shown]
        made = [self._row(rows.get(i.id), i, base) for i in rest]
        news = fit.fewest([r for r in made if r], self._cfg.weekly.news, self._cfg.first_lanes)
        limits, room = self._cfg.text, self._cfg.text.news_chars
        return WeeklyContent(
            highlights=[fit.short_highlight(h, limits.highlight_chars) for h in highlights],
            lead=article,
            news=[
                r.model_copy(update={"id": f"r{n}", "body": fit.short_body(r.body, room)})
                for n, r in enumerate(news, 1)
            ],
        )

    def _from_article(self, article: LeadArticle, base: texts.Ground) -> list[Highlight]:
        """'한눈에' 첫 줄에 쓸 핵심 기사의 글이 없을 때 — 기사의 제목과 첫 문장으로."""
        title = article.title.model_copy(update={"text": " ".join(article.title.text.split())})
        body = relations.body_for(article)
        row = Highlight(id="h1", figure=article.figure, title=title, body=body)
        done, _ = texts.checked(WeeklyContent(highlights=[row]), base, self._cfg)
        return [h for h in done.highlights if h.title.text and h.body]

    def _row(self, said: NewsRow | None, item: NewsItem, base: texts.Ground) -> NewsRow | None:
        """검사에 남는 소식 한 칸. 걸린 제목이나 글은 저장된 것으로 채우고,
        그래도 비면 싣지 않는다."""

        def kept(row: NewsRow) -> NewsRow:
            done, _ = texts.checked(WeeklyContent(news=[row]), base, self._cfg)
            empty = row.model_copy(update={"title": Sentence(), "body": []})
            return next(iter(done.news), empty)

        own = kept(_as_summarized(item))
        row = kept(said) if said else own
        title = row.title if row.title.text else own.title
        body = row.body or own.body
        if not (title.text and body):
            return None
        return row.model_copy(update={"title": title, "body": body})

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
            f"[길이] 한 문장 {cfg.text.sentence_chars}자까지, 낱말 {cfg.text.word_chars}자까지, "
            f"한눈에의 본문은 합쳐 {cfg.text.highlight_chars}자까지, "
            f"분야별 소식의 본문은 합쳐 {cfg.text.news_chars}자까지\n"
            f"[핵심 기사] {f'{lead} 로 정했다' if lead else '하나를 고른다'}"
            " — 이 소식이 한눈에의 첫 줄이다\n"
            f"{NO_NEWS if request.fields else ''}\n"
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

        def look(got: tuple[list[Highlight], dict[str, NewsRow], str]) -> list[str]:
            page = WeeklyContent(highlights=got[0], news=list(got[1].values()))
            return self._left_out(page, request, base)

        got = await self._ask(v.write, v.weekly_prompt, prompt, read, spending, look)
        found, rows, chosen = got
        # 검사에 그대로 남는 것을 앞으로 — 뒤의 예비 후보가 빈자리를 채운다
        kept, _ = texts.checked(WeeklyContent(highlights=found), base, cfg)
        whole = {h.id for h in kept.highlights if h.title.text and h.body}
        good = choice.spread([h for h in found if h.id in whole], items, chosen)
        rest = [h for h in found if h.id not in whole and chosen not in h.title.sources]
        return [*good, *rest], rows, chosen

    async def _lead(
        self,
        request: WriteRequest,
        lead: NewsItem,
        items: Mapping[str, NewsItem],
        base: texts.Ground,
        spending: Spending,
    ) -> LeadArticle:
        cfg = self._cfg
        size = cfg.weekly.lead_sentences
        shown = prompts.item_list(request.items, cfg, request.texts, full=(lead.id,))
        when, rows = spans.comparable(request.texts.get(lead.id, ""))
        codes = prompts.codes_of(lead, rows)
        if len(codes) < len(rows):
            logger.warning("periodical.compare_lost n=%d", len(rows) - len(codes))
            rows = rows if len(codes) > 1 else []
        side_by_side = (
            f"[견줄 수] {', '.join(codes)} ({when}) — 첫 도해 후보는 이 수를 견주는 bars 다\n"
            if rows
            else ""
        )
        prompt = (
            f"[핵심 기사의 소식] {lead.id}\n"
            f"[조건 말] {prompts.condition_list(cfg)}\n"
            f"[길이] 한 문장 {cfg.text.sentence_chars}자까지, 낱말 {cfg.text.word_chars}자까지, "
            f"본문 {f'{size.min}~{size.max}' if size.min < size.max else size.max}문장\n"
            f"[도해의 틀]\n{prompts.frames(cfg)}\n"
            f"{side_by_side}\n[소식]\n{shown}"
        )

        drew: list[Diagram] = []  # 다시 부탁한 답에 도해가 없어도 앞의 도해는 남는다

        def read(said: Mapping[str, Any]) -> LeadArticle | None:
            found = answers.lead(said, lead, items)
            if not found.title.text or not found.body:
                return None
            for t in answers.lead_titles(said):  # 검사를 지나는 첫 제목
                if texts.ai_reason(t.text, t.sources, base, cfg.text.sentence_chars) is None:
                    text = answers.two_lines(t.text)
                    found = found.model_copy(update={"title": t.model_copy(update={"text": text})})
                    break
            drawn = answers.diagrams(said.get("diagrams"), items)
            fits = [good for d in drawn if (good := texts.ai_diagram(d, base, cfg))]
            drew.extend(fits)
            best = min(fits, key=answers.plainness, default=None)
            return found.model_copy(update={"diagram": best})

        def look(got: LeadArticle) -> list[str]:
            told = self._left_out(WeeklyContent(lead=got), request, base)
            if got.diagram is None:
                told.append(NO_DRAWING)
            elif rows and answers.plainness(got.diagram):
                told.append(f"견줄 수({', '.join(rows)})를 쓴 bars 후보가 없다.")
            return told

        v = self._voices
        got = await self._ask(v.write, v.lead_prompt, prompt, read, spending, look)
        if got.diagram is None and drew:
            got = got.model_copy(update={"diagram": min(drew, key=answers.plainness)})
        return got

    def _left_out(self, page: Content, request: WriteRequest, base: texts.Ground) -> list[str]:
        """수에서 빠뜨린 조건과 집계 기간, 제목에서 빠뜨린 계획 — 한 번 더 부탁할 말."""
        lost = [p for p in texts.recheck(page, Cover(), base, self._cfg) if p.code == "condition"]
        told = [f"{p.text} — “{p.quote}”" for p in lost]
        told += [
            f"{where}: ‘{number}’ 은(는) {period} 의 집계다. 이 기간을 함께 적는다."
            for where, number, period in spans.missing(page, request.texts)
        ]
        told += [
            f"{where}의 제목 ‘{title}’: 자료에서는 계획·예정인 일이다. 제목에도 드러낸다."
            for where, title in plans.missing(page, request.texts)
        ]
        told += [
            f"‘{title}’의 큰 숫자 {number}: 제목이나 본문이 이 수가 무엇인지 말하지 않는다."
            " 이 수를 넣은 문장을 쓴다."
            for title, number in relations.unsaid(page.highlights)
        ]
        if isinstance(page, WeeklyContent) and not relations.note_tells(page.lead):
            told.append(
                f"큰 숫자 {page.lead.figure.measure.text}: `figure_note` 가 이 수를 말하지 않는다."
                " 이 수를 넣어 무엇인지 말하는 문장을 쓴다."
            )
        return told + [
            f"{where}: “{said}” — 자료에서는 누군가의 설명이다. 기관이 그렇게 설명했다고 쓴다."
            for where, said in relations.unattributed(page, request.texts)
        ]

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
        look: Callable[[T], list[str]] | None = None,
        mend: bool = False,
    ) -> T:
        """`read` 가 None 을 내면(형식이 틀렸다) 한 번만 다시 묻는다. `look` 이 빠진 것을 찾으면
        알려 한 번 더 묻고, 나아졌을 때만 바꾼다. 다시 묻지 못해도 앞의 답은 남는다. `mend` 면
        두 번째 답은 깨진 줄만 빼고 읽는다."""
        if llm is None:
            raise WriterFailed(NOT_CONNECTED)
        for text in (prompt, f"{prompt}\n\n{AGAIN}"):
            spending.check()
            got = await self._send(llm, system, text, spending)
            try:
                said = parse_object(got)
                if mend and text != prompt:
                    said = answers.unbroken(said)
                value = None if said is None or answers.broken(said) else read(said)
            except RecursionError:  # 지나치게 깊은 답 — 형식이 틀린 답일 뿐이다
                value = None
            if value is not None:
                wrong = look(value) if look else []
                if not wrong:
                    return value
                again = f"{prompt}\n\n{MISSED}\n" + "\n".join(f"- {w}" for w in wrong[:12])
                try:
                    better = await self._ask(llm, system, again, read, spending)
                except WriterFailed:
                    return value
                return better if len(look(better)) < len(wrong) else value
        logger.warning("periodical.bad_answer")
        raise WriterFailed(BAD_ANSWER)

    async def _send(self, llm: LLMPort, system: str, prompt: str, spending: Spending) -> str:
        with self._meter.measure() as tally:
            try:
                return await llm.complete(prompt, system=system, json_mode=True)
            except Exception as exc:  # 까닭의 갈래만 남긴다 — 예외의 글에 자료가 섞일 수 있다
                reason = call_failure(exc)
                logger.warning("periodical.ai reason=%s kind=%s", reason, type(exc).__name__)
                kind = AiLimitReached if reason in ("budget", "rate_limit") else WriterFailed
                raise kind(WHY.get(reason, FAILED)) from None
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
