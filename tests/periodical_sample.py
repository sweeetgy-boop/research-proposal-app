"""지어낸 주간 보고서 한 부 — 쪽·인쇄·한글 파일 시험이 함께 쓴다 (ADR 0147).
실제 기사·기관이 아니다."""

from __future__ import annotations

import io
from pathlib import Path

import yaml
from PIL import Image

from rra.adapters.rendering._periodical_fonts import PeriodicalFonts
from rra.adapters.rendering.periodical_pages import PeriodicalPages
from rra.domain.models.periodical_content import (
    AiProposal,
    BigFigure,
    Highlight,
    LeadArticle,
    NewsRow,
    Sentence,
    WeeklyContent,
)
from rra.domain.models.periodical_diagram import Measure, Principle, PrincipleRow
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.models.periodical_sheet import PeriodicalSheet, SheetGap, SheetSource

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
