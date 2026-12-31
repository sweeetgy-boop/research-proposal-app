"""분야 한 쪽의 글쓰기 (ADR 0152) — 분야마다 따로 묻는다. 주간과 월간이 같은 틀을 쓴다.

한 분야의 답을 받지 못해도 다른 쪽은 남고, 못 쓴 분야는 비워 `request.tell` 로 알린다. 묻고 다시
묻는 법과 비용은 `WritePeriodical` 의 것을 받아 쓴다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from typing import Any

from rra.application.ports.periodical_writer import Spending, WriteRequest, WriterFailed
from rra.domain.models.periodical import Cover, NewsItem
from rra.domain.models.periodical_content import (
    Content,
    FieldPage,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Diagram
from rra.domain.models.periodical_settings import FieldSpec, PeriodicalSettings
from rra.domain.rules import periodical_answers as answers
from rra.domain.rules import periodical_changes as changes
from rra.domain.rules import periodical_field_write as rules
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_fit as fit
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_prompts as prompts
from rra.domain.rules import periodical_text as texts

logger = logging.getLogger("rra.periodical")

LONG = "{what}: {n}자다. {most}자까지로 줄여 다시 쓴다."
FIGURE_UNSAID = "`figure_note` 가 큰 숫자를 말하지 않는다. 그 수를 넣어 무엇인지 말한다."
AHEAD = "“{said}” — 자료는 이 일을 앞으로 할 일로 적었다. 제목과 글 모두 앞일로 쓴다."
WRONG_CHANGE = (
    "“{said}” 의 {value} 은(는) 줄거나 늘어난 폭이 아니라 앞이나 뒤의 값이다."
    " ‘{value}(으)로 줄었다’처럼 쓴다."
)
UNPROVEN = "`summary` 가 비었거나 소식의 글로 확인되지 않는다. 출처와 함께 소식의 말로 다시 쓴다."
NOT_WRITTEN = "쓰지 못한 분야: {names}. {why}"
SLACK = 1.2  # 조금 넘은 글은 다시 묻지 않는다 — 비용이 든다. 넘친 쪽은 앱이 뒤 문장을 던다

Ask = Callable[..., Awaitable[Any]]
Row = Callable[[NewsRow | None, NewsItem, texts.Ground], NewsRow | None]
LeftOut = Callable[[Content, WriteRequest, texts.Ground], list[str]]


class FieldWriter:
    def __init__(self, cfg: PeriodicalSettings, ask: Ask, row: Row, left_out: LeftOut):
        """`ask(물음, 읽기, 비용, 살피기)`, `row(답, 소식, 바탕)` 은 검사에 남는 한 줄,
        `left_out(글, 부탁, 바탕)` 은 빠뜨린 조건 말."""
        self._cfg, self._ask, self._row, self._left_out = cfg, ask, row, left_out

    async def pages(
        self,
        request: WriteRequest,
        base: texts.Ground,
        main: Content,
        spending: Spending,
        asked: Collection[str] = (),
    ) -> list[FieldPage]:
        """분야마다 한 쪽. `main` 은 핵심 기사나 심층 주제까지 쓴 글 — 거기 쓴 소식은 되풀이하지
        않는다. `asked` 가 있으면 그 이름의 분야만."""
        kept, _ = texts.checked(main, base, self._cfg)
        used = fields.main_items(kept)
        out: list[FieldPage] = []
        failed: dict[str, list[str]] = {}
        for spec in request.fields:
            page = FieldPage(field=spec.id, label=spec.label)
            most = 1 + self._cfg.field_pages.others
            items = rules.shown(request.items, spec.id, used, most)
            if items and (not asked or parts.field_part(spec.label) in asked):
                try:
                    page = await self._page(spec, items, request, base, spending)
                except WriterFailed as e:  # 비용 상한도 — 뒤의 분야는 부르지 않고 멈춘다
                    failed.setdefault(str(e), []).append(spec.label)
                    logger.warning("periodical.field_failed kind=%s", type(e).__name__)
            out.append(page)
        for why, names in failed.items():
            request.tell(NOT_WRITTEN.format(names=", ".join(names), why=why))
        return out

    async def _page(
        self,
        spec: FieldSpec,
        items: Sequence[NewsItem],
        request: WriteRequest,
        base: texts.Ground,
        spending: Spending,
    ) -> FieldPage:
        cfg, own = self._cfg, self._cfg.field_pages
        known = {i.id: i for i in items}
        drew: list[Diagram] = []  # 다시 부탁한 답에 도해가 없어도 앞의 도해는 남는다

        def read(said: Mapping[str, Any]) -> tuple[str, FieldPage] | None:
            page = rules.page_from(said, spec.id, known)
            titles = [t for t in answers.lead_titles(said, own.title_chars) if t.text]
            if not page.body or not titles:
                return None
            named = next((i for i in answers.ids(said.get("main")) if i in known), "")
            cited = next((i for i in titles[0].sources if i in known), "")
            title = next((t for t in titles if self._passes(t, base)), titles[0])
            found = answers.diagrams(said.get("diagrams"), known)
            drew.extend(good for d in found if (good := texts.ai_diagram(d, base, cfg)))
            return named or cited or items[0].id, page.model_copy(update={"title": title})

        def look(got: tuple[str, FieldPage]) -> list[str]:
            return self._lost(got[1], request, base, known)

        shown = prompts.item_list(items, cfg, request.texts, full=(items[0].id,))
        head = [
            f"[호] {periods.label(request.period)}",
            f"[분야] {spec.label}",
            f"[조건 말] {prompts.condition_list(cfg)}",
            f"[길이] 한 문장 {cfg.text.sentence_chars}자까지, 요약 {own.summary_chars}자까지, "
            f"제목 {own.title_chars}자까지, 대표 소식의 글은 합쳐 {own.body_chars}자까지, "
            f"큰 숫자의 설명 {own.note_chars}자까지, 그 밖의 소식은 합쳐 {own.other_chars}자까지",
            f"[도해의 틀]\n{prompts.frames(cfg)}",
        ]
        if (day := request.written_on) and day <= request.period.end:
            head.insert(1, f"[쓰는 날] {day.isoformat()} — 이 날 뒤의 일은 아직 일어나지 않았다")
        prompt = "\n".join(head) + f"\n\n[소식]\n{shown}"
        lead, page = await self._ask(prompt, read, spending, look)
        return self._settled(lead, page, items, drew, base)

    def _settled(
        self,
        lead: str,
        page: FieldPage,
        items: Sequence[NewsItem],
        drew: Sequence[Diagram],
        base: texts.Ground,
    ) -> FieldPage:
        """검사에 남는 것으로 채운 쪽 — 걸린 제목이나 글은 저장된 요약으로."""
        first = next(i for i in items if i.id == lead)
        main = self._row(NewsRow(id="r1", title=page.title, body=page.body), first, base)
        said = {r.title.sources[0]: r for r in page.others}
        chars = self._cfg.field_pages.other_chars
        rest = [
            r.model_copy(update={"body": fit.short_body(r.body, chars)})
            for i in items
            if i.id != lead and (r := self._row(said.get(i.id), i, base)) and _ours(r.title)
        ]
        page = rules.with_rows(rules.explained(page), main, rest)
        fits = [d for d in drew if main and set(d.sources) & set(main.title.sources)]
        best = min(fits, key=answers.plainness, default=None)
        summary = page.summary if self._passes(page.summary, base) else Sentence()
        return page.model_copy(update={"diagram": best, "summary": summary})

    def _passes(self, s: Sentence, base: texts.Ground) -> bool:
        limit = self._cfg.text.sentence_chars
        return texts.ai_reason(s.text, s.sources, base, limit) is None

    def _lost(
        self,
        page: FieldPage,
        request: WriteRequest,
        base: texts.Ground,
        known: Mapping[str, NewsItem],
    ) -> list[str]:
        """한 번 더 부탁할 말 — 빠뜨린 조건·기간, 계획을 끝난 일로 쓴 글, 많이 넘친 글."""
        own, only = self._cfg.field_pages, WeeklyContent(field_pages=[page])
        told = self._left_out(only, request, base)
        ahead = [
            p.quote for p in texts.recheck(only, Cover(), base, self._cfg) if p.code == "ahead"
        ]
        late = [said for _, said in changes.mistimed(only, request.texts, known, request.period)]
        told += [AHEAD.format(said=said) for said in dict.fromkeys([*ahead, *late])]
        told += [
            WRONG_CHANGE.format(said=said, value=value)
            for _, said, value in changes.misread(only, request.texts)
        ]
        if page.figure.measure.value and not rules.explained(page).figure.measure.value:
            told.append(FIGURE_UNSAID)
        if not self._passes(page.summary, base):
            told.append(UNPROVEN)
        body = " ".join(s.text for s in page.body)
        for what, said, most in (
            ("요약", page.summary.text, own.summary_chars),
            ("제목", page.title.text, own.title_chars),
            ("대표 소식의 글", body, own.body_chars),
        ):
            if len(said) > SLACK * most:
                told.append(LONG.format(what=what, n=len(said), most=most))
        return told


def _ours(title: Sentence) -> bool:
    """우리말 제목인가 — 영어 제목이 그대로 찍히지 않게, 옮기지 못한 소식은 싣지 않는다."""
    return any("가" <= c <= "힣" for c in title.text)
