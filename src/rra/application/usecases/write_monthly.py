"""월간호의 글쓰기 (ADR 0147) — 쪽 묶음마다 따로 묻는다.

주간의 `WritePeriodical` 을 잇는다: 묻고 다시 묻는 법, 비용, 빠진 조건 찾기, 소식 한 칸 채우기가
같은 함수다. 한 묶음이 실패해도 나머지는 남는다 — 못 쓴 묶음은 비워 두고 `request.tell` 로 알린다.
출처·수·이름의 검사로 버리는 일은 주간처럼 부르는 쪽(`periodical_desk`)이 한다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.application.ports.periodical_writer import Spending, WriteRequest, WriterFailed
from rra.application.usecases.write_periodical import (
    NO_DRAWING,
    NOTHING,
    WritePeriodical,
    WriterVoices,
    _as_summarized,
)
from rra.domain.models.periodical import MonthPlan, NewsItem, Suggestion
from rra.domain.models.periodical_content import (
    Content,
    DayLine,
    DeepArticle,
    Highlight,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    Sentence,
    WeekRow,
)
from rra.domain.models.periodical_diagram import BeforeAfter, Diagram
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_month_answers as month_answers
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_spans as spans
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.trust import escape_untrusted

logger = logging.getLogger("rra.periodical")

NO_TOPIC = "심층 주제의 소식이 고른 소식에 없습니다. 핵심과 심층 주제를 다시 골라 주십시오."
TOPIC_LEFT_OUT = (
    "심층 주제가 이달의 핵심에 없습니다. 첫 줄에 두려면 핵심에서 하나를 빼고 다시 써 주십시오."
)
MISSED_ROWS = "빠진 줄이 있다: {names}. 빠뜨리지 않는다."
NO_LIMIT = "한계나 반대되는 결과를 말한 소식이 있어 보인다. 있으면 notes 하나를 그것으로 쓴다."
NO_STAGES = "상자가 없다. 소식이 말한 갈래로 나눈다."


@dataclass(frozen=True)
class MonthlyPrompts:
    """묶음마다의 지시문 — 모두 같은 [지킬 것] 뒤에 붙는다."""

    rules: str
    glance: str
    flow: str
    stages: str
    figures: str
    news: str
    ideas: str


@dataclass(frozen=True)
class _Month:
    """한 호의 바탕."""

    request: WriteRequest
    spending: Spending
    base: texts.Ground
    items: Mapping[str, NewsItem]
    glance: Sequence[Suggestion]
    topic: Suggestion

    @property
    def front(self) -> list[str]:
        """핵심에 오른 소식."""
        return list(dict.fromkeys(i for s in self.glance for i in s.items))


class WriteMonthly(WritePeriodical):
    """`PeriodicalWriterPort` — 월간은 여기서, 나머지는 주간의 것 그대로."""

    def __init__(
        self,
        voices: WriterVoices,
        monthly: MonthlyPrompts,
        meter: LLMCostMeterPort,
        cfg: PeriodicalSettings,
    ):
        super().__init__(voices, meter, cfg)
        self._prompts = monthly

    async def write(self, request: WriteRequest, *, spending: Spending) -> Content:
        if request.period.kind != "monthly":
            return await super().write(request, spending=spending)
        m = self._month(request, spending)
        failed: dict[str, WriterFailed] = {}

        async def part(name: str, ask: Awaitable[dict[str, object]]) -> dict[str, object]:
            try:
                return await ask
            except WriterFailed as e:  # 비용 상한도 — 뒤의 묶음은 부르지 않고 멈춘다
                failed[name] = e
                logger.warning("periodical.month_part_failed kind=%s", type(e).__name__)
                return {}

        # 중요한 것부터 — 비용 상한에 닿으면 뒤의 것이 빈다
        done: dict[str, object] = await part(parts.GLANCE, self._glance(m))
        front = await part(parts.STAGES, self._stages(m))
        if front:
            back = await part(parts.FIGURES, self._figures(m))
            done["deep"] = DeepArticle(**front, **back)
        else:  # 앞쪽이 없으면 뒤쪽만으로는 읽을 수 없다
            failed[parts.FIGURES] = failed[parts.STAGES]
        done |= await part(parts.FLOW, self._flow(m))
        done |= await part(parts.NEWS, self._news(m))
        done |= await part(parts.IDEAS, self._ideas(m))
        if not done:
            raise next(iter(failed.values()))
        for why in dict.fromkeys(map(str, failed.values())):
            names = ", ".join(n for n in parts.PARTS if n in failed and str(failed[n]) == why)
            request.tell(f"쓰지 못한 묶음: {names}. {why}")
        return MonthlyContent(**done)

    def _month(self, request: WriteRequest, spending: Spending) -> _Month:
        items = {i.id: i for i in request.items}
        if not items:
            raise WriterFailed(NOTHING)
        plan = parts.known_only(request.plan or MonthPlan(), items)
        topic = parts.chosen_topic(plan)
        if topic is None:
            raise WriterFailed(NO_TOPIC)
        glance, has_topic = parts.glance(plan, self._cfg.monthly.highlights)
        if not has_topic:
            request.tell(TOPIC_LEFT_OUT)
        base = texts.ground(request.items, self._cfg, request.texts)
        return _Month(request, spending, base, items, glance, topic)

    async def _part(
        self,
        m: _Month,
        prompt: str,
        head: Sequence[str],
        items: Sequence[NewsItem],
        read: Callable[[Mapping[str, Any]], dict[str, object] | None],
        look: Callable[[dict[str, object]], list[str]],
        *,
        full: Sequence[str] = (),
        brief: bool = False,
    ) -> dict[str, object]:
        """묶음 하나를 묻는다. `full` 의 소식은 글을 길게, `brief` 면 요약과 수만 보인다."""
        cfg = self._cfg
        ai = cfg.ai.model_copy(update={"lead_chars": cfg.monthly.deep_chars})
        shown = prompts.item_list(
            items,
            cfg.model_copy(update={"ai": ai}),
            {} if brief else m.request.texts,
            full=full,
        )
        said = [
            f"[호] {periods.label(m.request.period)}",
            f"[조건 말] {prompts.condition_list(cfg)}",
            *head,
        ]
        return await self._ask(
            self._voices.write,
            f"{self._prompts.rules}\n\n{prompt}",
            "\n".join(said) + f"\n\n[소식]\n{shown}",
            read,
            m.spending,
            look,
        )

    def _lost(self, m: _Month, made: dict[str, object]) -> list[str]:
        """수에서 빠뜨린 조건과 집계 기간."""
        return self._left_out(MonthlyContent(**made), m.request, m.base)

    def _sentence_chars(self, more: str) -> str:
        return f"[길이] 한 문장 {self._cfg.text.sentence_chars}자까지, {more}"

    def _passes(self, text: str, sources: Sequence[str], base: texts.Ground) -> bool:
        limit = self._cfg.text.sentence_chars
        return texts.ai_reason(text, sources, base, limit) is None

    def _first(self, found: Iterable[Sentence], base: texts.Ground) -> Sentence:
        """검사를 지나는 첫 글."""
        return next((s for s in found if self._passes(s.text, s.sources, base)), Sentence())

    # ── 2쪽 ──────────────────────────────────────────────
    async def _glance(self, m: _Month) -> dict[str, object]:
        chars = self._cfg.text.highlight_chars
        rows = "\n".join(
            f"- {s.id}: {escape_untrusted(s.title)} ({', '.join(s.items)})" for s in m.glance
        )
        items = [m.items[i] for i in m.front]

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            got = month_answers.highlights(said.get("highlights"), m.glance, m.items)
            return {"highlights": [got[s.id] for s in m.glance if s.id in got]} if got else None

        def look(made: dict[str, object]) -> list[str]:
            have = {h.id for h in made["highlights"]}
            gone = [s.id for s in m.glance if s.id not in have]
            told = [MISSED_ROWS.format(names=", ".join(gone))] if gone else []
            return told + self._lost(m, made)

        head = [
            self._sentence_chars(
                f"낱말 {self._cfg.text.word_chars}자까지, 본문은 합쳐 {chars}자까지"
            ),
            f"[고른 핵심]\n{rows}",
        ]
        made = await self._part(m, self._prompts.glance, head, items, read, look)
        got = {h.id: h for h in made["highlights"]}
        rows_ = [self._highlight(got.get(s.id), s, m) for s in m.glance]
        done = [
            h.model_copy(update={"id": f"h{n}", "body": fit.short_body(h.body, chars)})
            for n, h in enumerate((h for h in rows_ if h), 1)
        ]
        return {"highlights": done, "accent": "h1"} if done else {}

    def _highlight(self, said: Highlight | None, pick: Suggestion, m: _Month) -> Highlight | None:
        """검사에 남는 한 줄 — 걸린 제목은 고른 핵심의 제목으로, 글은 저장된 요약으로."""
        items = [m.items[i] for i in pick.items]
        row = said or Highlight(id="h1", figure=answers.figure({}, m.items, items[0].id))
        done, _ = texts.checked(MonthlyContent(highlights=[row]), m.base, self._cfg)
        kept = next(iter(done.highlights), row.model_copy(update={"title": Sentence(), "body": []}))
        title = (
            kept.title
            if kept.title.text
            else self._first([Sentence(text=pick.title, sources=pick.items)], m.base)
        )
        body = (
            kept.body
            or [
                s
                for i in items
                for s in _as_summarized(i).body
                if self._passes(s.text, s.sources, m.base)
            ][:2]
        )
        if not (title.text and body):
            return None
        return row.model_copy(update={"title": title, "body": body})

    # ── 3쪽 ──────────────────────────────────────────────
    async def _flow(self, m: _Month) -> dict[str, object]:
        own = self._cfg.monthly
        weeks = parts.by_week(m.request.period, m.request.items)
        shown = [i for _, rows in weeks.values() for i in rows]
        if not shown:
            return {}
        listed = "\n".join(
            f"- {w}({periods.range_label(week)}): {', '.join(i.id for i in rows) or '소식 없음'}"
            for w, (week, rows) in weeks.items()
        )
        known = {w: (week.start, {i.id: i for i in rows}) for w, (week, rows) in weeks.items()}

        def flow(lead: list[Sentence], lines: Mapping[Any, list[DayLine]]) -> MonthFlow:
            rows = [
                WeekRow(start=week.start, end=week.end, lines=lines.get(week.start, []))
                for week, _ in weeks.values()
            ]
            return MonthFlow(lead=lead, weeks=rows)

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            lines = month_answers.flow_lines(said.get("weeks"), known)
            if not any(lines.values()):
                return None
            return {"flow": flow(answers.sentences(said.get("lead"), 3), lines)}

        def look(made: dict[str, object]) -> list[str]:
            got = {w.start: w.lines for w in made["flow"].weeks}
            gone = [w for w, (week, rows) in weeks.items() if rows and not got[week.start]]
            told = [MISSED_ROWS.format(names=", ".join(gone))] if gone else []
            return told + self._lost(m, made)

        head = [
            self._sentence_chars("흐름표의 한 줄은 45자까지"),
            f"[주마다 줄 수] {own.week_lines}",
            f"[굵은 줄] {len(weeks)}",
            f"[주마다의 소식]\n{listed}",
        ]
        made = await self._part(m, self._prompts.flow, head, shown, read, look, brief=True)
        got = {w.start: w.lines for w in made["flow"].weeks}
        lines = {
            week.start: self._week_lines(got[week.start], rows, m) for week, rows in weeks.values()
        }
        return {"flow": flow(made["flow"].lead, lines)}

    def _week_lines(
        self, said: Sequence[DayLine], items: Sequence[NewsItem], m: _Month
    ) -> list[DayLine]:
        """검사에 남는 줄을 날짜 차례로. 소식이 있는 주가 비면 저장된 제목이나 요약으로 한 줄 —
        "확인된 소식 없음" 이라고 찍히지 않게."""
        kept = [x for x in said if self._passes(x.text.text, x.text.sources, m.base)]
        if not kept:
            first = sorted(items, key=lambda i: i.id not in m.front)
            stored = (s for i in first for s in (_as_summarized(i).title, *_as_summarized(i).body))
            text = self._first(stored, m.base)
            kept = [DayLine(text=text)] if text.text else []
        kept = sorted(kept, key=lambda x: not x.strong)[: self._cfg.monthly.week_lines]
        strong = next((x for x in kept if x.strong), None)
        kept = [x.model_copy(update={"strong": x is strong}) for x in kept]
        return sorted(kept, key=lambda x: m.items[x.text.sources[0]].published.value)

    # ── 4·5쪽 ────────────────────────────────────────────
    def _deep_items(self, m: _Month) -> list[NewsItem]:
        return parts.deep_items(m.topic, m.request.items, self._cfg.monthly.deep_items)

    def _about(self, m: _Month) -> str:
        title = escape_untrusted(m.topic.title)
        return f"[심층 주제] {title} ({', '.join(m.topic.items)})"

    async def _stages(self, m: _Month) -> dict[str, object]:
        own = self._cfg.monthly

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            titles = answers.lead_titles(said)
            body = answers.with_bold(said.get("body"), 6)
            if not titles or not body:
                return None
            title = self._first(titles, m.base)
            title = title if title.text else titles[0]
            two = title.model_copy(update={"text": answers.two_lines(title.text)})
            stages = month_answers.stages(said.get("stages"))
            field = m.items[m.topic.items[0]].field
            return {"field": field, "title": two, "body": body, "stages": stages[: own.stages]}

        def look(made: dict[str, object]) -> list[str]:
            told = [] if made["stages"] else [NO_STAGES]
            return told + self._lost(m, {"deep": DeepArticle(**made)})

        head = [
            self._about(m),
            self._sentence_chars("사례는 60자까지"),
            f"[상자 수] {own.stages}\n[사례 수] {own.cases}",
        ]
        items = self._deep_items(m)
        made = await self._part(
            m, self._prompts.stages, head, items, read, look, full=m.topic.items
        )
        checked, _ = texts.checked(MonthlyContent(deep=DeepArticle(**made)), m.base, self._cfg)
        if not checked.deep.title.text:  # 제목이 모두 걸렸다 — 고른 주제의 제목은 검사를 지났다
            given = Sentence(text=answers.two_lines(m.topic.title), sources=m.topic.items)
            made["title"] = given
        return made

    async def _figures(self, m: _Month) -> dict[str, object]:
        cfg, own = self._cfg, self._cfg.monthly
        items = self._deep_items(m)
        rows = [(i.id, *spans.comparable(m.request.texts.get(i.id, ""))) for i in items]
        rows = [r for r in rows if r[2]][:2]
        compare = "\n".join(f"- {i}: {', '.join(found)} ({when})" for i, when, found in rows)
        limits = parts.says_limits(m.topic.items, m.request.texts, own.limit_words)

        drew: list[Diagram] = []

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            drawn = answers.diagrams(said.get("diagrams"), m.items)
            notes = month_answers.notes(said.get("notes"))
            if not drawn and not notes:
                return None
            drew.extend(drawn)  # 다시 부탁한 답에 도해가 없어도 앞의 도해는 남는다
            return {
                "diagrams": self._drawings(drawn, m.base),
                "dark": month_answers.note(said.get("dark"), "dark"),
                "notes": parts.best_notes(notes, own.notes),
            }

        def look(made: dict[str, object]) -> list[str]:
            told = [] if made["diagrams"] else [NO_DRAWING]
            if limits and not any(n.limit for n in (made["dark"], *made["notes"])):
                told.append(NO_LIMIT)
            return told + self._lost(m, {"deep": DeepArticle(**made)})

        head = [
            self._about(m),
            self._sentence_chars("짧은 글의 본문은 합쳐 130자까지"),
            f"[짧은 글 수] {own.notes}",
            f"[도해의 틀]\n{prompts.frames(cfg)}",
            *([f"[견줄 수] 이 가운데 같은 것을 잰 수로 bars 를 낸다\n{compare}"] if rows else []),
        ]
        made = await self._part(
            m, self._prompts.figures, head, items, read, look, full=m.topic.items
        )
        return made | {"diagrams": self._drawings(drew, m.base)}

    def _drawings(self, found: Sequence[Diagram], base: texts.Ground) -> list[Diagram]:
        """검사를 지난 것에서 밝은 바탕에 놓을 하나와 어두운 상자의 전후 비교 하나."""
        fits = [d for d in found if texts.ai_diagram(d, base, self._cfg)]
        light = [d for d in fits if not isinstance(d, BeforeAfter)]
        dark = [d for d in fits if isinstance(d, BeforeAfter)]
        best = [min(rows, key=answers.plainness) for rows in (light, dark) if rows]
        return best[: self._cfg.monthly.diagrams]

    # ── 6·7쪽 ────────────────────────────────────────────
    async def _news(self, m: _Month) -> dict[str, object]:
        chars = self._cfg.text.news_chars
        deep = [i for i in m.topic.items if i in m.items]
        per_field = self._cfg.monthly.news_per_field
        items = parts.news_items(m.request.items, m.front, deep, per_field)
        if not items:
            return {}

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            got = answers.news(said.get("news"), {i.id: i for i in items})
            return {"news": list(got.values())} if got else None

        def look(made: dict[str, object]) -> list[str]:
            return self._lost(m, made)

        head = [self._sentence_chars(f"본문은 합쳐 {chars}자까지")]
        made = await self._part(m, self._prompts.news, head, items, read, look)
        said = {r.title.sources[0]: r for r in made["news"]}
        rows: list[NewsRow | None] = [self._row(said.get(i.id), i, m.base) for i in items]
        return {
            "news": [
                r.model_copy(update={"id": f"r{n}", "body": fit.short_body(r.body, chars)})
                for n, r in enumerate((r for r in rows if r), 1)
            ]
        }

    async def _ideas(self, m: _Month) -> dict[str, object]:
        most = self._cfg.monthly.proposals
        ids = dict.fromkeys([*m.topic.items, *m.front])

        def read(said: Mapping[str, Any]) -> dict[str, object] | None:
            insights = answers.with_bold(said.get("insights"), 4)
            found = month_answers.proposals(said.get("proposals"))
            if not insights and not found:
                return None
            return {"insights": insights, "proposals": found[:most]}

        def look(made: dict[str, object]) -> list[str]:
            return self._lost(m, made)

        head = [self._sentence_chars("할 일과 쓰임은 저마다 120자까지"), f"[제안 수] {most}"]
        items = [m.items[i] for i in ids]
        return await self._part(m, self._prompts.ideas, head, items, read, look)
