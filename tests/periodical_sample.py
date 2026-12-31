"""지어낸 주간·월간 보고서 한 부씩 — 쪽·인쇄·한글 파일 시험이 함께 쓴다 (ADR 0147).
실제 기사·기관이 아니다."""

from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

import yaml
from PIL import Image

from rra.adapters.rendering._periodical_fonts import PeriodicalFonts
from rra.adapters.rendering.periodical_pages import PeriodicalPages
from rra.domain.models.periodical_content import (
    AheadLine,
    AiProposal,
    BigFigure,
    DayLine,
    DeepArticle,
    FieldPage,
    Highlight,
    Implication,
    Implications,
    ImpliedFact,
    InfoBar,
    InfoCard,
    InfoFigure,
    Infographic,
    InfoSide,
    InfoStep,
    LeadArticle,
    MonthFlow,
    MonthlyContent,
    NewsRow,
    NoteBlock,
    PastNews,
    ProjectProposal,
    Research,
    SeenElsewhere,
    Sentence,
    Stage,
    StageCase,
    StudyEntry,
    WeeklyContent,
    WeekRow,
)
from rra.domain.models.periodical_diagram import (
    Bar,
    Bars,
    BeforeAfter,
    Measure,
    Principle,
    PrincipleRow,
    Side,
)
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_sheet import (
    PeriodicalSheet,
    SheetField,
    SheetFoot,
    SheetGap,
    SheetSource,
    SheetStudy,
)
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules.periodical_period import period_of, weeks_of

CONFIG = Path(__file__).resolve().parents[1] / "config"
FONTS = PeriodicalFonts(CONFIG / "periodicals/fonts")
PAGES = PeriodicalPages(FONTS, CONFIG / "periodicals/pages.css")


def settings() -> PeriodicalSettings:
    return PeriodicalSettings(**yaml.safe_load((CONFIG / "periodicals.yaml").read_text("utf-8")))


def picture(fmt: str = "JPEG", size: tuple[int, int] = (300, 424)) -> bytes:
    out = io.BytesIO()
    Image.linear_gradient("L").resize(size).convert("RGB").save(out, fmt)
    return out.getvalue()


def said(text: str, *sources: str) -> Sentence:
    return Sentence(text=text, sources=list(sources))


def figure(value: str = "", unit: str = "", word: str = "") -> BigFigure:
    return BigFigure(measure=Measure(value=value, unit=unit), word=word)


def rail() -> Principle:
    return Principle(
        title="지어낸 원리 그림", caption="(시험용)", condition="지어낸 조건", sources=["n1"],
        rows=[
            PrincipleRow(name="첫째 상태", note="지어낸 설명", state="지어낸 까닭 → 지어낸 결과",
                         arrows="in", shape="bent", tone="warm"),
            PrincipleRow(name="둘째 상태", note="지어낸 설명"),
            PrincipleRow(name="셋째 상태", note="지어낸 설명", state="다른 까닭 → 다른 결과",
                         arrows="out", shape="gap", tone="cool"),
        ],
    )  # fmt: skip


def content(**changes: object) -> WeeklyContent:
    body = said("가상의 시험선에서 점검차를 시험했다.", "n1")
    base = WeeklyContent(
        highlights=[
            Highlight(id="h1", figure=figure("12", "대"), title=said("지어낸 점검차"), body=[body]),
            Highlight(id="h2", figure=figure("300", "km"), title=said("지어낸 거리"),
                      body=[said("한 번에 달리는 거리다.", "n2")]),
            Highlight(id="h3", figure=figure(word="첫 공개"), title=said("지어낸 노선"),
                      body=[said("가상 도시의 노선이다.", "n1", "n2")]),
        ],
        lead=LeadArticle(
            field="track", title=said("보이지 않는\n틈을 찾는다"), body=[body, body],
            diagram=rail(), figure=figure("42", "개"), figure_note=[said("지어낸 값이다.", "n1")],
            meaning=AiProposal(id="meaning", sentences=[said("지어낸 제안을 검토한다.", "n1")]),
        ),
        news=[
            NewsRow(id="r1", lane="news", field="vehicle", title=said("가상 열차 소식"),
                    body=[body]),
            NewsRow(id="r2", lane="overseas", field="track", title=said("가상 논문"),
                    body=[said("지어낸 논문이다.", "n2")]),
        ],
    )  # fmt: skip
    return base.model_copy(update=changes)


def sheet(**changes: object) -> PeriodicalSheet:
    cfg = settings()
    base = PeriodicalSheet(
        kind="weekly", masthead="가상 연구동향", kind_label="주간", issue_label="제7호",
        period_label="2031년 3월 2주", range_label="2031. 3. 10. ~ 3. 16.", department="가상 부서",
        cover_title="틈을 찾다", cover_subtitle="지어낸 부제 한 줄", palette=cfg.palettes[0],
        strip=cfg.weekly.strip, accent="h2", content=content(), numbers={"n1": 1, "n2": 2},
        lane_labels={x.id: x.label for x in cfg.lanes},
        field_labels={x.id: x.label for x in cfg.fields},
        pages={"h1": 3},
        gaps=[SheetGap(lane="patent", label="특허", text="이번 주 확인된 자료 없음")],
        sources=[
            SheetSource(number=1, item="n1", text="가상신문, 지어낸 기사, 2031. 3. 11.",
                        url="https://example.com/a?b=1&c=2"),
            SheetSource(number=2, item="n2", text="Imaginary Journal, Made-up title, 2031. 3. 12.",
                        url="javascript:alert(1)"),
        ],
        meaning_heading="우리 연구원에 주는 의미", notes_heading="읽기 전에",
        notes=["표지 그림은 내용을 표현한 삽화입니다."],
    )  # fmt: skip
    return base.model_copy(update=changes)


def month(weeks: int = 5, **changes: object) -> MonthlyContent:
    """2031년 1월호(다섯 주), 2027년 2월호(네 주), 2031년 3월호(여섯 주)."""
    day = {4: date(2027, 2, 1), 5: date(2031, 1, 1), 6: date(2031, 3, 1)}[weeks]
    flow = []
    for n, week in enumerate(weeks_of(period_of("monthly", day))):
        lines = [DayLine(day=min(week.start + timedelta(days=d), week.end), strong=not d,
                         text=said(f"지어낸 소식 {n}-{d}", "n1")) for d in range(4)]  # fmt: skip
        flow.append(WeekRow(start=week.start, end=week.end, lines=lines))
    stages = [
        Stage(id=f"s{n}", name=f"단계 {n}", note="지어낸 설명", cases=[
            StageCase(name="가상 사례", text=said("지어낸 시험이다.", "n1")) for _ in range(3)
        ]) for n in range(1, 5)
    ]  # fmt: skip
    percent = [Measure(value=v, unit="%") for v in ("48", "24", "41~47", "63")]
    deep = DeepArticle(
        field="vehicle", title=said("사람과\n기계"), body=[said("지어낸 글이다.", "n2")],
        stages=stages,
        diagrams=[
            Bars(title="지어낸 막대", condition="최댓값", sources=["n1"],
                 bars=[Bar(label="하나", note="작은 글", measure=percent[0]),
                       Bar(label="둘", measure=percent[1])]),
            BeforeAfter(title="지어낸 비교", condition="시연 결과", sources=["n2"],
                        before=Side(label="처음", measure=percent[2]),
                        after=Side(label="다시", measure=percent[3])),
        ],
        dark=NoteBlock(id="dark", title=said("다시 재 본 값"), body=[said("지어낸 글.", "n2")]),
        notes=[NoteBlock(id=f"a{n}", title=said(f"짧은 글 {n}"), body=[said("지어낸 글.", "n1")])
               for n in (1, 2)],
    )  # fmt: skip
    highlights = (content().highlights * 2)[:5]
    base = MonthlyContent(
        highlights=[h.model_copy(update={"id": f"m{n}"}) for n, h in enumerate(highlights)],
        flow=MonthFlow(lead=[said("지어낸 한 달이다.", "n1")], weeks=flow), deep=deep,
        news=content().news, insights=[said("지어낸 시사점이다.", "n1")],
        proposals=[
            ProjectProposal(id=f"p{n}", title=f"지어낸 과제 {n}", basis=[said("근거 글.", "n1")],
                            work="지어낸 할 일", use="지어낸 쓰임", checked=n > 1)
            for n in (1, 2, 3)
        ],
    )  # fmt: skip
    return base.model_copy(update=changes)


def month_sheet(made: MonthlyContent | None = None, **changes: object) -> PeriodicalSheet:
    cfg = settings()
    base = {
        "kind": "monthly", "kind_label": "월간", "period_label": "2031년 1월호",
        "palette": cfg.palettes[1], "strip": cfg.monthly.strip, "accent": "m0",
        "content": made or month(), "gaps": [],
        "empty_week": "지어낸 소식 없음", "proposal_note": "제안은 지어낸 의견이다.",
    }  # fmt: skip
    return sheet(**(base | changes))


def field_sheet(kind: str = "weekly", sources: int = 2) -> PeriodicalSheet:
    """분야마다 한 쪽 — 첫 분야는 칸이 모두 차고, 둘째는 다른 쪽에 실은 소식만, 셋째는 비었다."""
    bar = {"label": "이름", "note": "설명", "about": "약"}
    bars = [Bar(**bar, measure=Measure(value=str(n), unit="개")) for n in (1, 2)]
    full = FieldPage(
        field="track", summary=said("요약", "n1"),
        figure=BigFigure(item="n1", measure=Measure(value="1", unit="개")),
        figure_note=[said("설명", "n1")],
        title=said("제목", "n1"), body=[said("본문", "n1")],
        diagram=Bars(title="도해", caption="설명", condition="조건", sources=["n1"], bars=bars),
        others=[NewsRow(id="o1", title=said("제목", "n2"), body=[said("본문", "n2")])],
        elsewhere=[SeenElsewhere(text=said("다른 쪽", "n2"), where="lead")],
        meaning=AiProposal(id="m", heading="의미", sentences=[said("의미", "n1")]),
        past=[PastNews(issue="a1", issue_label="1월 1주", title="지난 소식", outlet="기관")],
        ahead=[AheadLine(when="2031. 5.", text=said("일정", "n1"))],
    )  # fmt: skip
    away = SeenElsewhere(text=said("핵심", "n1"), where="lead")
    pages = [full, FieldPage(field="vehicle", elsewhere=[away]), FieldPage(field="policy")]
    first, make = (4, sheet) if kind == "weekly" else (6, month_sheet)
    made = content() if kind == "weekly" else month(4)
    made.news, made.field_pages = [], pages
    heads = [
        SheetField(field=p.field, number=n + 1, label="분야", page=first + n)
        for n, p in enumerate(pages)
    ]
    heads[2] = heads[2].model_copy(update={"empty": "자료 없음", "searched": "찾은 곳"})
    listed = [
        SheetSource(number=n, item=f"n{n}", text=f"가상신문, 지어낸 기사 {n}, 2031. 3. 11.")
        for n in range(1, sources + 1)
    ]
    return make(
        **{"content" if kind == "weekly" else "made": made},
        layout="fields6",
        fields=heads,
        see={"lead": 3, "deep": 4},
        related={"n1": "차량", "n2": "궤도"},
        gaps=[SheetGap(lane="patent", label="빈 분야", text="없음")],
        sources=listed, lane_labels={}, field_labels={}, empty_week="",
    )  # fmt: skip


def info_box() -> Infographic:
    """인포그래픽 — 값의 막대와 기준에 견준 막대, 단계, 큰 수, 아래의 견줌."""

    def of(value: str, unit: str, item: str = "n1") -> BigFigure:
        return BigFigure(item=item, measure=Measure(value=value, unit=unit))

    return Infographic(
        title="지어낸 견줌", subtitle="작은 제목", caution="지어낸 조건의 결과다.",
        cards=[
            InfoCard(id="c1", tag="갈래", title=said("단계", "n1", "n2"),
                     steps=[InfoStep(label="물", note="처음"), InfoStep(label="얼음", note="끝")],
                     figures=[InfoFigure(figure=of("7", "%"), after="넘게",
                                         label=said("설명", "n1"))],
                     body=[said("글", "n1", "n2")]),
            InfoCard(id="c2", tag="갈래", title=said("값", "n1"), bars=[
                InfoBar(label="하나", figure=of("20", "개")),
                InfoBar(label="둘", figure=of("50", "개"), strong=True)]),
            InfoCard(id="c3", tag="갈래", title=said("비율", "n1"), bars=[
                InfoBar(label="기준 쪽", against="base"),
                InfoBar(label="견준 쪽", figure=of("25", "%"), against="more", strong=True)]),
        ],
        sides=[InfoSide(id="v1", title=said("나음", "n1"), body=[said("글", "n1")]),
               InfoSide(id="v2", better=False, title=said("못함", "n2"), body=[said("글", "n1")])],
    )  # fmt: skip


def study_sheet(kind: str = "weekly") -> PeriodicalSheet:
    """연구 칸·쪽 아래 출처(·시사점)가 있는 모양 (ADR 0150)."""
    base = field_sheet(kind)
    entries = [
        StudyEntry(id=f"e{n}", item=f"n{n}", title=said("연구", f"n{n}"),
                   body=[said("글", f"n{n}")]) for n in (1, 2)
    ]  # fmt: skip
    made = base.content.model_copy(deep=True)
    made.field_pages[0].meaning = None
    made.field_pages[0].research = Research(topic="" if kind == "weekly" else "주제",
                                            entries=entries)  # fmt: skip
    made.field_pages[1].infographic = info_box()
    if kind == "weekly":
        made.lead.meaning = AiProposal(id="meaning")
        made.lead.research = Research(entries=entries)
    else:
        made.insights, made.proposals = [], []
        fact = ImpliedFact(label="국내", text=said("사실", "n1"))
        row = Implication(id="i1", title="제목", facts=[fact, fact], reading="해석")
        made.implications = Implications(lead="앞글", point="굵은 글", rows=[row])
    pages = [*range(2, base.fields[0].page + 1)]
    if kind == "monthly":
        pages.append(fields.ideas_page(made))
    return base.model_copy(update={
        "content": made, "layout": "research6", "meaning_heading": "",
        "studies": {"n1": SheetStudy(side="world", label="종류", line="기관"),
                    "n2": SheetStudy(side="home", label="종류", line="기관")},
        "feet": {n: [SheetFoot(number=n, text="가상신문")] for n in pages},
    })  # fmt: skip
