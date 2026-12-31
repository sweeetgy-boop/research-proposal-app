"""종이 한 부의 글 칸 하나하나에 서로 다른 표식을 넣고, 쪽·PDF·한글 파일에 모두 있는지 본다
(ADR 0147). 모델에 글 칸을 더하면 표식이 들어가거나 `NOT_PRINTED` 에 까닭과 함께 있어야 한다."""

import asyncio
import io
import re
import typing
import zipfile
from datetime import date
from html import unescape

import pymupdf
import pytest
from defusedxml import ElementTree
from pydantic import BaseModel

from rra.adapters.printing.chromium import ChromiumPrinter
from rra.adapters.rendering import periodical_hwpx, periodical_svg
from rra.domain.models import periodical_diagram as D
from rra.domain.models.periodical_content import (
    DayLine,
    MonthlyContent,
    WeeklyContent,
)
from rra.domain.models.periodical_settings import Palette
from rra.domain.models.periodical_sheet import PeriodicalSheet
from tests.adapters.test_periodical_printer import chromium
from tests.periodical_sample import (
    FONTS,
    PAGES,
    content,
    field_sheet,
    month,
    month_sheet,
    picture,
    said,
    sheet,
    study_sheet,
)

NOT_PRINTED = {
    "about": "심층 글을 쓸 때 고른 주제 — 견주기용",
    "id": "칸의 이름", "kind": "종류", "item": "내부 번호", "sources": "내부 번호",
    "by": "사람·AI 표시 — 저장용", "bold": "text 안의 구절", "lane": "설정의 id",
    "field": "설정의 id", "accent": "칸의 이름", "url": "링크 주소", "issue": "재료가 된 호의 id",
    "side": "나라 안팎 — 놓는 자리", "where": "이어지는 곳의 종류", "layout": "모양의 이름",
    "arrows": "모양", "against": "기준과 견주는 쪽", "shape": "모양", "tone": "모양",
}  # fmt: skip
ELSEWHERE = {  # 그 종류의 종이에는 자리가 없는 칸
    "weekly": {"proposal_note", "empty_week"},
    "monthly": {"meaning_heading", "lane_labels", "gaps"},
}


def _measure(n=1):
    return D.Measure(value=str(n), unit="개")


def _weekly(heading, diagram):
    made = content()
    made.lead.meaning.heading, made.lead.diagram = heading, diagram
    return sheet(
        content=made, meaning_heading="" if heading else "의미",
        lane_labels={"news": "가", "overseas": "나"}, field_labels={"vehicle": "다", "track": "라"},
    )  # fmt: skip


def _monthly():
    made = month(4)
    made.flow.weeks[2].lines = made.flow.weeks[3].lines = []
    made.flow.weeks[1].lines = [DayLine(day=date(2031, 2, 11), text=said("글", "n1"))]
    side = {"label": "이름", "measure": _measure(), "lines": ["하나", "둘"]}
    made.deep.diagrams[0].caption = "설명"
    made.deep.diagrams[1] = D.BeforeAfter(
        title="비교", caption="설명", condition="조건", before=D.Side(**side), after=D.Side(**side)
    )
    notes = {made.flow.weeks[3].start.isoformat(): "모으지 않음"}
    return month_sheet(made, field_labels={"vehicle": "다", "track": "라"}, week_notes=notes)


COMMON = {"title": "도해", "caption": "설명", "condition": "조건", "sources": ["n1"]}
STEP = D.FlowStep(label="단계", note="설명", measure=_measure())
ROW = D.PrincipleRow(name="상태", note="설명", state="글", arrows="in")


SHEETS = {
    "주간·원리": lambda: _weekly("", D.Principle(**COMMON, rows=[ROW, ROW])),
    "주간·흐름": lambda: _weekly("제안의 제목", D.Flow(**COMMON, steps=[STEP, STEP, STEP])),
    "월간": _monthly,
    "주간·분야 쪽": lambda: field_sheet("weekly"),
    "월간·분야 쪽": lambda: field_sheet("monthly"),
    "주간·연구 칸": lambda: study_sheet("weekly"),
    "월간·연구 칸": lambda: study_sheet("monthly"),
}


def marked(made):
    """(표식을 넣은 종이, 표식 → 칸 이름). 비어 있지 않은 글 칸만 바꾼다."""
    names: dict[str, str] = {}
    skip = NOT_PRINTED.keys() | ELSEWHERE[made.kind]

    def go(value, where):
        if isinstance(value, Palette):
            return value
        if isinstance(value, BaseModel):
            new = {k: v if k in skip else go(v, f"{type(value).__name__}.{k}") for k, v in value}
            return value.model_copy(update=new)
        if isinstance(value, dict):
            return {k: go(v, where) for k, v in value.items()}
        if isinstance(value, list):
            return [go(v, where) for v in value]
        if isinstance(value, str) and value:
            mark = f"표{len(names) + 101}"
            names[mark] = where
            return mark
        return value

    return go(made, ""), names


def text_fields(kind, seen=None):
    """그 모델에서 닿는 글 칸 모두 — "모델.칸"."""
    seen = set() if seen is None else seen
    if typing.get_args(kind):
        return set().union(*(text_fields(x, seen) for x in typing.get_args(kind)))
    if not isinstance(kind, type) or not issubclass(kind, BaseModel) or kind in seen:
        return set()
    seen.add(kind)
    out = set()
    for name, spec in kind.model_fields.items():
        if name in NOT_PRINTED or spec.annotation is Palette:
            continue
        if "str" in re.findall(r"\w+", str(spec.annotation)) or spec.annotation is str:
            out.add(f"{kind.__name__}.{name}")
        out |= text_fields(spec.annotation, seen)
    return out


def squeezed(text):
    return re.sub(r"\s", "", text)


def missing(names, text):
    return {names[m] for m in names if m not in squeezed(text)}


def test_every_text_field_has_a_mark_in_one_of_the_sheets():
    used = set()
    for make in SHEETS.values():
        used |= set(marked(make())[1].values())
    every = text_fields(PeriodicalSheet) | text_fields(WeeklyContent) | text_fields(MonthlyContent)
    # FieldPage.label 은 나중에 다시 열 때를 위한 저장용 — 찍는 이름은 SheetField.label
    known = {"FieldPage.label"}
    known |= {
        f"PeriodicalSheet.{x}" for x in ("numbers", "pages", "see", "studies")
    }  # 소식·칸 id → 수
    assert len(every) > 40 and every - used - known == set()


@pytest.mark.parametrize("name", SHEETS)
def test_every_text_is_on_the_page(name):
    made, names = marked(SHEETS[name]())
    page = PAGES.html(made, picture()).split("<body", 1)[1]
    assert missing(names, unescape(re.sub(r"<[^>]*>", " ", page))) == set()


@chromium
@pytest.mark.parametrize("name", SHEETS)
def test_every_text_is_in_the_pdf(name):
    made, names = marked(SHEETS[name]())
    pdf = asyncio.run(ChromiumPrinter().pdf(PAGES.html(made, picture()))).pdf
    with pymupdf.open(stream=io.BytesIO(pdf), filetype="pdf") as doc:
        assert missing(names, "".join(p.get_text() for p in doc)) == set()


@pytest.mark.parametrize("name", SHEETS)
def test_every_text_is_in_the_hwpx(name, monkeypatch):
    """표지와 도해는 그림이라 그려 넣은 글로 본다."""
    drawn = []
    paint = periodical_svg.rasterize

    def kept(svg, *args, **more):
        drawn.extend(re.findall(r"<text[^>]*>([^<]*)</text>", svg))
        return paint(svg, *args, **more)

    monkeypatch.setattr(periodical_svg, "rasterize", kept)
    monkeypatch.setattr(periodical_hwpx, "rasterize", kept)
    made, names = marked(SHEETS[name]())
    data = periodical_hwpx.PeriodicalHwpx(FONTS).render(made, picture())
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        sections = [n for n in z.namelist() if n.startswith("Contents/section")]
        text = " ".join("".join(ElementTree.fromstring(z.read(n)).itertext()) for n in sections)
    assert missing(names, text + " ".join(drawn)) == set()
