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
    AiProposal,
    BigFigure,
    DayLine,
    DeepArticle,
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
from rra.domain.models.periodical_sheet import PeriodicalSheet, SheetGap, SheetSource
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
