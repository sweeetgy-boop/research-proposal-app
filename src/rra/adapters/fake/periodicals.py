"""정기 보고서의 가짜 어댑터 — 가짜 모드에서 여섯 단계가 끝까지 된다. 소식은 지어낸 것이다."""

from __future__ import annotations

import html
import io
import zipfile
from collections.abc import Sequence
from datetime import timedelta

from rra.application.ports.periodical_cover import CoverBrief, PaintedCover
from rra.application.ports.periodical_print import Printed
from rra.application.ports.periodical_writer import ItemSummary, Spending, WriteRequest
from rra.domain.models.periodical import (
    CoverTopic,
    FoundItem,
    MonthPlan,
    NewsItem,
    Period,
    SourceDate,
    SourceFailure,
    SourceFind,
    Suggestion,
)
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    Content,
    DayLine,
    DeepArticle,
    FieldPage,
    Highlight,
    LeadArticle,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    ProjectProposal,
    Sentence,
    Stage,
    StageCase,
    WeeklyContent,
    WeekRow,
)
from rra.domain.models.periodical_diagram import BeforeAfter, Diagram, Flow, FlowStep, Side
from rra.domain.models.periodical_settings import FieldSpec, Palette
from rra.domain.models.periodical_sheet import PeriodicalSheet
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules.periodical_compare import Fault
from rra.domain.rules.periodical_compare_plant import is_planted
from rra.domain.rules.periodical_field_write import shown
from rra.domain.rules.periodical_fields import main_items
from rra.domain.rules.periodical_layout import sentences_of
from rra.domain.rules.periodical_period import weeks_of
from rra.domain.rules.report_checks import Doubt
from rra.domain.rules.report_compare import Item

# (갈래, 분야, 며칠째, 제목, 글)
_NEWS = (
    ("news", "safety", 0, "가상 노선의 야간 점검 방식 개편",
     "가상 노선의 야간 점검 시간이 90분에서 30분으로 줄었다. 점검 장비를 새로 들였다."),
    ("news", "policy", 2, "지어낸 철도 안전 지침 개정",
     "지어낸 안전 지침은 점검 기록을 5년 이상 보관하게 한다. 기록 방식도 정했다."),
    ("news", "vehicle", 3, "시험용 차량의 제동 시연",
     "시험용 차량이 시연에서 최대 120km로 달리다 멈췄다. 제동 거리는 공개하지 않았다."),
    ("domestic", "track", 1, "레일 마모를 사진으로 재는 방법",
     "레일 마모를 사진으로 재는 방법을 다뤘다. 오차가 약 2mm로 나타났다."),
    ("domestic", "ai_data", 4, "소리로 찾는 베어링 이상",
     "소리로 베어링 이상을 찾는 방법을 다뤘다. 정확도가 95%에서 81%로 떨어진 조건도 밝혔다."),
    ("overseas", "signal", 2, "Imaginary Line Signalling Study",
     "가상 노선의 신호 설비를 바꾼 사례를 살폈다. 운행 간격이 6분에서 4분으로 짧아졌다."),
)  # fmt: skip


class FakePeriodicalSource:
    id = "fake"
    lanes = ("news", "domestic", "overseas", "patent")

    async def find(self, lane: str, period: Period, fields: Sequence[FieldSpec]) -> SourceFind:
        known = {f.id for f in fields}
        weeks = weeks_of(period) if period.kind == "monthly" else [period]
        items = []
        for week in weeks:
            tag = f"{week.start:%m%d}"
            for row_lane, field, day, title, text in _NEWS:
                if row_lane == lane:
                    at = week.start + timedelta(days=day)
                    items.append(self._item(lane, field if field in known else "", title, text,
                                            f"{tag}-{field}", SourceDate(raw=at.isoformat(),
                                            value=at, precision="day")))  # fmt: skip
        if lane == "news" and items:
            late = period.end + timedelta(days=1)
            items.append(self._item(lane, "", "기간이 지난 뒤에 나온 소식", "기간 밖의 글이다.",
                                    "late", SourceDate(raw=late.isoformat(), value=late,
                                    precision="day")))  # fmt: skip
            items.append(self._item(lane, "", "날짜를 모르는 소식 하나", "날짜가 없다.", "undated",
                                    SourceDate()))  # fmt: skip
        return SourceFind(items=items, asked=[self.id])

    def _item(
        self, lane: str, field: str, title: str, text: str, tag: str, published: SourceDate
    ) -> FoundItem:
        return FoundItem(
            source=self.id,
            lane=lane,
            field=field,
            title=title,
            outlet="가상 매체",
            published=published,
            url=f"https://example.org/{lane}/{tag}",
            text=text,
        )

    async def read(self, item: NewsItem) -> str:
        return next((text for *_, title, text in _NEWS if title == item.title), "")


class FakeDownSource:
    """늘 연결되지 않는 자료원 — '없음'과 '확인하지 못함'이 다르게 보이는지 볼 수 있다."""

    id = "fake_down"
    lanes = ("patent",)

    async def find(self, lane: str, period: Period, fields: Sequence[FieldSpec]) -> SourceFind:
        failed = SourceFailure(source=self.id, reason="connection")
        return SourceFind(asked=[self.id], failed=[failed])

    async def read(self, item: NewsItem) -> str:
        return ""


def _s(text: str, *items: NewsItem) -> Sentence:
    return Sentence(text=text, sources=[i.id for i in items])


def _body(item: NewsItem) -> list[Sentence]:
    return [_s(item.summary or item.title, item)]


def _figure(item: NewsItem) -> BigFigure:
    fact = next((f for f in reversed(item.facts)), None)
    if fact is None or not item.summary or fact.text not in item.summary:
        return BigFigure(item=item.id, word="새 소식")
    return BigFigure(item=item.id, measure=fact.measure)


def _diagram(item: NewsItem) -> Diagram:
    plain = [f for f in item.facts if not f.conditions]
    if len(plain) >= 2 and plain[0].measure.unit == plain[1].measure.unit:
        return BeforeAfter(
            title="달라진 값",
            sources=[item.id],
            before=Side(label="이전", measure=plain[0].measure),
            after=Side(label="이후", measure=plain[1].measure),
        )
    return Flow(
        title="일의 차례",
        sources=[item.id],
        steps=[FlowStep(label="자료 모으기"), FlowStep(label="견주기"), FlowStep(label="고치기")],
    )


class FakePeriodicalWriter:
    """요약과 제목을 옮기기만 하는 글쓰기. 부를 때마다 정해진 비용을 센다."""

    cost_usd = 0.01

    def _pay(self, spending: Spending) -> None:
        spending.check()
        spending.add(self.cost_usd)

    async def summarize(
        self,
        items: Sequence[FoundItem],
        *,
        spending: Spending,
        fields: Sequence[FieldSpec] = (),
    ) -> list[ItemSummary | None]:
        self._pay(spending)
        return [
            ItemSummary(summary=i.text.split(". ")[0].rstrip(".") + ".") if i.text.strip() else None
            for i in items
        ]

    async def plan(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        highlights: int,
        topics: int,
        spending: Spending,
    ) -> MonthPlan:
        self._pay(spending)
        rows = [i for i in items if i.summary]
        return MonthPlan(
            highlights=[
                Suggestion(id=f"h{n}", title=i.title, reason=i.summary, items=[i.id])
                for n, i in enumerate(rows[: highlights + 2], 1)
            ],
            topics=[
                Suggestion(id=f"d{n}", title=i.title, reason=i.summary, items=[i.id])
                for n, i in enumerate(rows[:topics], 1)
            ],
        )

    async def topics(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        n: int,
        palettes: Sequence[Palette],
        spending: Spending,
    ) -> list[CoverTopic]:
        self._pay(spending)
        words = ("밤의 점검", "새 지침", "레일을 보다", "멈추는 힘")
        return [
            CoverTopic(
                id=f"t{at + 1}",
                title=words[at % len(words)],
                subtitle=item.title[:28],
                reason=item.summary,
                items=[item.id],
                palette=palettes[at % len(palettes)].id if palettes else "",
            )
            for at, item in enumerate(items[:n])
        ]

    async def write(self, request: WriteRequest, *, spending: Spending) -> Content:
        self._pay(spending)
        items = list(request.items)
        if request.period.kind == "monthly":
            made = self._month(request, items)
            if request.fields:
                made = made.model_copy(
                    update={
                        "news": [],
                        "insights": [],
                        "proposals": [],
                        "field_pages": _field_pages(request, items, made),
                    }
                )
            return parts.only(made, request.parts) if request.parts else made
        lead = next((i for i in items if i.id == request.lead), items[0])
        rest = [i for i in items if i is not lead]
        made = WeeklyContent(
            highlights=[_highlight(n, i) for n, i in enumerate([lead, *rest][:3], 1)],
            lead=LeadArticle(
                field=lead.field,
                title=_s(lead.title, lead),
                body=_body(lead),
                diagram=_diagram(lead),
                figure=_figure(lead),
                figure_note=_body(lead),
                meaning=AiProposal(
                    id="meaning",
                    heading="먼저 해 볼 일",
                    sentences=[_s("같은 방법을 우리 노선에서 작게 시험해 볼 수 있다.", lead)],
                ),
            ),
            news=[_row(n, i) for n, i in enumerate(rest, 1)],
        )
        if not request.fields:
            return made
        plain = made.lead.model_copy(update={"meaning": AiProposal(id="meaning")})
        pages = _field_pages(request, items, made)
        return made.model_copy(update={"lead": plain, "news": [], "field_pages": pages})

    def _month(self, request: WriteRequest, items: list[NewsItem]) -> MonthlyContent:
        plan, by_id = request.plan or MonthPlan(), {i.id: i for i in items}
        picked = [by_id[i] for h in plan.highlights if h.id in plan.picks for i in h.items[:1]]
        topic = next((t for t in plan.topics if t.id == plan.topic), None)
        lead = by_id[topic.items[0]] if topic else items[0]
        others = [i for i in items if i is not lead and i.summary][:4] or [lead]
        return MonthlyContent(
            highlights=[_highlight(n, i) for n, i in enumerate(picked, 1)],
            flow=MonthFlow(
                lead=[_s("점검과 안전에 관한 소식이 이어졌다.", *items[:3])],
                weeks=[
                    WeekRow(
                        start=w.start,
                        end=w.end,
                        lines=[
                            DayLine(text=_s(i.title, i), strong=i in picked)
                            for i in items
                            if i.published.value and w.start <= i.published.value <= w.end
                        ][:4],
                    )
                    for w in weeks_of(request.period)
                ],
            ),
            deep=DeepArticle(
                field=lead.field,
                about=topic.title if topic else "",
                title=_s(lead.title, lead),
                body=_body(lead),
                stages=[
                    Stage(
                        id=f"s{n}",
                        name=name,
                        note="사례를 모아 살핀다",
                        cases=[StageCase(name="사례", text=_s(i.summary, i))],
                    )
                    for n, (name, i) in enumerate(
                        zip(("모으기", "찾기", "견주기", "고치기"), others * 4, strict=False), 1
                    )
                ],
                diagrams=[_diagram(lead), _diagram(others[0])],
                dark=NoteBlock(id="dark", title=_s(lead.title, lead), body=_body(lead)),
                notes=[
                    NoteBlock(id=f"b{n}", title=_s(i.title, i), body=_body(i), limit=n == 1)
                    for n, i in enumerate(others[:2], 1)
                ],
            ),
            news=[_row(n, i) for n, i in enumerate(items, 1)],
            insights=[_s("자료를 같은 기준으로 모으는 일이 먼저다.", lead)],
            proposals=[
                ProjectProposal(
                    id="p1",
                    title="점검 자료 기준 만들기",
                    basis=_body(lead),
                    work="부품별 점검 자료를 같은 기준으로 모은다.",
                    use="점검 장비를 견줄 때 쓴다.",
                )
            ],
        )


def _field_pages(
    request: WriteRequest, items: list[NewsItem], main: WeeklyContent | MonthlyContent
) -> list[FieldPage]:
    used = main_items(main)
    out = []
    for f in request.fields:
        rows = [i for i in shown(items, f.id, used, 5) if i.summary]
        page = FieldPage(field=f.id, label=f.label)
        if rows:
            first, *rest = rows
            fig = _figure(first)
            page = page.model_copy(
                update={
                    "summary": _s(first.summary, first),
                    "figure": fig if fig.measure.value else BigFigure(),
                    "figure_note": _body(first) if fig.measure.value else [],
                    "title": _s(first.title, first),
                    "body": _body(first),
                    "diagram": _diagram(first),
                    "others": [_row(n, i) for n, i in enumerate(rest, 1)],
                }
            )
        out.append(page)
    return out


class FakePeriodicalCompare:
    """늘 같다고 한다. 글에 "거꾸로" 가 있거나 앱이 끼운 글이면 다르다고, "모르는" 이 있으면
    답하지 않는다 — 화면에서 세 갈래를 모두 볼 수 있게."""

    async def compare(self, items: Sequence[Item]) -> dict[int, list[Doubt]]:
        return {
            n: [Doubt("ai_converse", "", "")] if "거꾸로" in i.sentence or is_planted(i) else []
            for n, i in enumerate(items)
            if "모르는" not in i.sentence
        }


class FakePeriodicalRewrite:
    async def rewrite(self, faults: Sequence[Fault]) -> list[str]:
        return [f.text.replace("거꾸로", "").strip() for f in faults]


def _highlight(n: int, item: NewsItem) -> Highlight:
    return Highlight(id=f"h{n}", figure=_figure(item), title=_s(item.title, item), body=_body(item))


def _row(n: int, item: NewsItem) -> NewsRow:
    return NewsRow(
        id=f"r{n}",
        lane=item.lane,
        field=item.field,
        title=_s(item.title, item),
        body=_body(item),
    )


class FakeCoverPainter:
    """기본 표지에 몇 번째인지만 적어 다른 그림인 척한다."""

    def __init__(self, base: bytes, *, cost_usd: float = 0.05):
        self._base, self._cost = base, cost_usd
        self.usd_each = cost_usd

    async def paint(self, brief: CoverBrief) -> PaintedCover:
        note = f"fake {brief.variant}".encode()
        comment = b"\xff\xfe" + (len(note) + 2).to_bytes(2, "big") + note
        data = self._base[:2] + comment + self._base[2:]
        return PaintedCover(data=data, width=1654, height=2339, cost_usd=self._cost)


class FakePeriodicalPages:
    def missing(self, sheet: PeriodicalSheet) -> list[str]:
        """그림글자는 글꼴에 없는 셈 친다."""
        said = " ".join([sheet.cover_title, *(text for _, text, _ in sentences_of(sheet.content))])
        return sorted({c for c in said if ord(c) > 0xFFFF})

    def html(self, sheet: PeriodicalSheet, cover: bytes) -> str:
        """자리 이름과 글만 있는 쪽 — 배치는 진짜 어댑터의 일이다."""
        said = [
            ("cover.title", sheet.cover_title),
            ("cover.subtitle", sheet.cover_subtitle),
            *(
                (
                    slot,
                    " ".join([text, *(f"[{sheet.numbers[i]}]" for i in ids if i in sheet.numbers)]),
                )
                for slot, text, ids in sentences_of(sheet.content)
                if text
            ),
            *(("sources", f"[{s.number}] {s.text}") for s in sheet.sources),
            *(("notes", n) for n in sheet.notes),
        ]
        head = " · ".join((sheet.masthead, sheet.kind_label, sheet.issue_label, sheet.period_label))
        rows = "".join(
            f'<p data-slot="{html.escape(slot)}">{html.escape(text)}</p>' for slot, text in said
        )
        return (
            f'<!DOCTYPE html><html lang="ko"><meta charset="utf-8">'
            f"<title>{html.escape(head)}</title><h1>{html.escape(head)}</h1>{rows}</html>"
        )


class FakePeriodicalPrinter:
    async def pdf(self, html: str) -> Printed:
        body = b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        body += b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        body += b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]>>endobj\n"
        return Printed(pdf=body + b"trailer<</Root 1 0 R>>\n%%EOF\n")


class FakePeriodicalHwpx:
    def render(self, sheet: PeriodicalSheet, cover: bytes) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("mimetype", "application/hwp+zip")
            z.writestr("Preview/PrvText.txt", f"{sheet.masthead} {sheet.issue_label}")
        return out.getvalue()
