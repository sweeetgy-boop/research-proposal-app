"""인포그래픽 칸의 규칙 (ADR 0150). 글과 수는 모두 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.models.periodical import SourceDate
from rra.domain.models.periodical_content import BigFigure, InfoBar, Sentence
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_infographic as rules
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_text as texts
from tests.domain.test_periodical_research import CFG, entry, month, study
from tests.periodical_sample import info_box

TEXT = "물과 얼음을 견주니 7% 넘게 줄고 비용은 25% 많았다. 하나는 20개, 둘은 50개였다."
STUDIES = (study(5, text=TEXT), study(6, text=TEXT))
AT = "fields.track.infographic"


def box(**more):
    text = info_box().model_dump_json().replace('"n1"', '"n5"').replace('"n2"', '"n6"')
    return type(info_box()).model_validate_json(text).model_copy(update=more)


def made(own=None, *entries, studies=STUDIES):
    one = month(*entries, studies=list(studies))
    page = one.content.field_pages[0]
    page = page.model_copy(
        update={"infographic": own or box(), "research": page.research if entries else None}
    )
    return one.model_copy(
        update={"content": one.content.model_copy(update={"field_pages": [page]})}
    )


def found(one):
    return {(p.slot, p.code) for p in flow.fix_problems(one, CFG) if p.slot.startswith(AT)}


def bar(value="", unit="%", against="", item="n5"):
    figure = BigFigure(item=item, measure=Measure(value=value, unit=unit)) if value else BigFigure()
    return InfoBar(label="이름", figure=figure, against=against)


def card(**more):
    own = box()
    return own.model_copy(update={"cards": [own.cards[0].model_copy(update=more)]})


# ── 막대 ─────────────────────────────────────────────────
def test_the_length_of_a_bar_comes_from_its_value():
    assert rules.shares([bar("20", "개"), bar("50", "개")]) == [40.0, 100.0]
    more = [bar(against="base"), bar("25", against="more")]
    assert rules.shares(more) == [80.0, 100.0]
    assert [rules.bar_text(b) for b in more] == ["기준", "+25%"]
    less = [bar(against="base"), bar("25", against="less")]
    assert rules.shares(less) == [100.0, 75.0] and rules.bar_text(less[1]) == "-25%"


@pytest.mark.parametrize(
    "bars",
    [
        [bar("20", "개")],
        [bar("20", "개"), bar("50", "km")],
        [bar("20~30", "개"), bar("50", "개")],
        [bar(against="base"), bar("25", "개", "more")],
        [bar(against="base"), bar("25")],
        [bar(against="base"), bar(against="base"), bar("25", against="more")],
        [bar("25", against="more"), bar("30", against="more")],
        [bar(against="base"), bar("125", against="less")],
    ],
)
def test_bars_that_cannot_be_compared_are_refused(bars):
    assert rules.shares(bars) is None
    one = made(card(bars=bars))
    assert (f"{AT}.c1", rules.BARS) in set(rules.misfits(one.content, one))


def test_cards_of_one_kind_are_counted():
    cards = [c.model_copy(update={"tag": t}) for c, t in zip(box().cards, "가나가", strict=True)]
    assert rules.tags(cards) == ["가 1", "나", "가 2"]


# ── 글과 수 ──────────────────────────────────────────────
def test_a_good_box_passes_and_its_sources_are_at_the_foot():
    one = made()
    assert not found(one)
    sheet = layout.sheet(one, CFG)
    assert {"n5", "n6"} <= sheet.numbers.keys()
    page = next(f.page for f in sheet.fields if f.field == "track")
    assert {sheet.numbers["n5"], sheet.numbers["n6"]} <= {f.number for f in sheet.feet[page]}
    assert fields.names(one.content)[f"{AT}.v1"] == "track 인포그래픽 4번째 칸"


@pytest.mark.parametrize(
    "own",
    [
        card(body=[Sentence(text="비용은 99% 많았다.", sources=["n5"])]),
        card(figures=[box().cards[0].figures[0].model_copy(
            update={"figure": BigFigure(item="n5", measure=Measure(value="99", unit="%"))})]),
        card(bars=[bar(against="base"), bar("99", against="more")]),
        box(caution="모두 99곳의 결과다."),
        box(title="99곳을 견주면"),
    ],
)  # fmt: skip
def test_a_number_that_is_not_in_the_studies_is_refused_wherever_it_is(own):
    one = made(own)
    base = texts.ground(flow.basis(one), CFG)
    with pytest.raises(texts.TextRejected):
        texts.edited(None, one.content, base, CFG)
    assert found(one)


def test_an_ai_box_loses_the_bars_when_one_value_is_not_in_the_studies():
    one = made(card(bars=[bar(against="base"), bar("99", against="more")]))
    done, dropped = texts.checked(one.content, texts.ground(flow.basis(one), CFG), CFG)
    assert dropped and not done.field_pages[0].infographic.cards[0].bars


def told(one):
    return {why for _, why in rules.misfits(one.content, one)}


def test_a_box_uses_only_studies_whose_day_is_known():
    news = card(body=[Sentence(text="역이다.", sources=["n1"])])
    assert rules.NOT_STUDY in told(made(news))
    other = [bar("20", "개", item="n9"), bar("50", "개")]
    assert rules.NOT_STUDY in told(made(card(bars=other)))
    undated = STUDIES[0].model_copy(update={"published": SourceDate(raw="")})
    assert rules.UNDATED in told(made(studies=(undated, STUDIES[1])))


def test_a_page_has_either_the_studies_or_the_box():
    assert rules.NOT_BOTH in told(made(None, entry(5), entry(6)))


def test_the_caution_and_the_titles_must_be_there():
    assert rules.NO_CAUTION in {w for _, w in rules.problems(made(box(caution="")).content)}
    assert rules.NO_TITLE in {w for _, w in rules.problems(made(box(title="")).content)}


def test_the_box_is_only_in_the_new_shape():
    one = made()
    old, _ = fields.turned(one, fields.BY_FIELD, CFG)
    assert old.content.field_pages[0].infographic is None
    back, _ = fields.turned(old, fields.STUDIED, CFG)
    assert back.content == one.content
