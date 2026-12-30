"""도해의 이름과 값 — 자료에서 다른 이름의 것이 분명할 때만 말한다. 글은 지어낸 것이다."""

import pytest

from rra.domain.models.periodical_diagram import Bar, Bars, BeforeAfter, Measure, Side
from rra.domain.rules.periodical_pairs import swapped


def bars(east: str, west: str) -> Bars:
    rows = [("동쪽 구간", east), ("서쪽 구간", west)]
    return Bars(
        sources=["n1"], bars=[Bar(label=x, measure=Measure(value=v, unit="건")) for x, v in rows]
    )


@pytest.mark.parametrize(
    "source",
    [
        "동쪽 구간은 12건, 서쪽 구간은 8건이었다.",
        "동쪽 구간 | 12건\n서쪽 구간 | 8건",
        "점검한 곳은 둘이다. 동쪽 구간은 12건이었다. 서쪽 구간은 8건이었다.",
    ],
)
def test_a_value_under_another_name_is_told(source):
    assert swapped(bars("12", "8"), {"n1": source}) == []
    told = [("동쪽 구간", "8 건"), ("서쪽 구간", "12 건")]
    assert swapped(bars("8", "12"), {"n1": source}) == told


@pytest.mark.parametrize(
    "source",
    [
        "동쪽 구간은 서쪽 구간(8건)보다 많은 12건이었다.",
        "Section A had 12 cases and section B had 8.",
        "점검은 모두 20건이었다.",
        "",
    ],
)
def test_what_cannot_be_known_is_not_told(source):
    assert swapped(bars("12", "8"), {"n1": source}) == []


def test_other_drawings():
    sides = [Side(label=x, measure=Measure(value=v, unit="분")) for x, v in (("새 방법", "90"),
             ("옛 방법", "30"))]  # fmt: skip
    drawn = BeforeAfter(sources=["n1"], before=sides[0], after=sides[1])
    assert swapped(drawn, {"n1": "옛 방법은 90분, 새 방법은 30분 걸린다."})
    assert swapped(None, {}) == []
