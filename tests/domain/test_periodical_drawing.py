"""도해의 배치 (ADR 0147) — 견본의 레일 그림을 그대로 만들고, 아무 값이나 넣어도 겹치지 않는다."""

import random

import pytest

from rra.domain.models.periodical_diagram import (
    Bar,
    Bars,
    BeforeAfter,
    Flow,
    FlowStep,
    Measure,
    Principle,
    PrincipleRow,
    Side,
)
from rra.domain.rules.periodical_drawing import WIDTH, Box, Stroke, Words, draw, draw_field, wrap


def width_of(text, size, weight, serif=False):
    """한글 1em, 나머지 0.6em — 실제 글꼴보다 넓게."""
    return sum(size if ord(c) > 0x2E7F else size * 0.6 for c in text)


def measure(value="", unit=""):
    return Measure(value=value, unit=unit)


def words(drawing):
    return [s for s in drawing.shapes if isinstance(s, Words)]


def area(w):
    wide = width_of(w.text, w.size, w.weight, w.serif) + w.spacing * len(w.text)
    left = w.x - {"start": 0, "middle": wide / 2, "end": wide}[w.anchor]
    return left, w.y - w.size * 0.78, left + wide, w.y + w.size * 0.12


def apart(a, b):
    return a[2] <= b[0] + 1 or b[2] <= a[0] + 1 or a[3] <= b[1] + 1 or b[3] <= a[1] + 1


def check(drawing):
    """글끼리 겹치지 않고, 모두 그림 안에 있다."""
    areas = [area(w) for w in words(drawing)]
    for n, a in enumerate(areas):
        assert a[0] >= -1 and a[2] <= WIDTH + 1 and a[1] >= -4 and a[3] <= drawing.height + 4
        for b in areas[n + 1 :]:
            assert apart(a, b), (a, b)
    for box in (s for s in drawing.shapes if isinstance(s, Box) and not s.outline):
        spot = (box.x, box.y, box.x + box.width, box.y + box.height)
        assert spot[3] <= drawing.height + 1 and spot[2] <= WIDTH + 1
        assert all(apart(a, spot) for a in areas)


def test_the_rail_picture_has_the_sample_geometry():
    rows = [
        PrincipleRow(name="첫째", note="설명", state="상태", arrows="in", shape="bent",
                     tone="warm"),
        PrincipleRow(name="둘째", note="설명"),
        PrincipleRow(name="셋째", note="설명", state="상태", arrows="out", shape="gap",
                     tone="cool"),
    ]  # fmt: skip
    made = draw(Principle(rows=rows), width_of)
    assert made.height == 500
    ties = [s for s in made.shapes if isinstance(s, Box)]
    assert len(ties) == 60 and {(t.width, t.height) for t in ties} == {(17, 68)}
    assert [t.y + 34 for t in ties[::20]] == [92, 262, 425]
    assert ties[1].x == pytest.approx(294.6)
    paths = [s.path for s in made.shapes if isinstance(s, Stroke)]
    assert ("M250 92 H470 C530 92 545 67 590 67 C635 67 645 117 690 117 C735 117 745 92 800 92 "
            "H1010") in paths  # fmt: skip
    assert "M250 425 H618 M642 425 H1010" in paths and "M270 34 H400" in paths
    by_text = {w.text: w for w in words(made)}
    name = by_text["첫째"]
    assert (name.y, name.size, name.weight) == (88, 31, 800)
    assert name.ink == "accent_text"  # 작은 글에는 글자용 색
    check(made)


TEXTS = ["", "짧음", "두 낱말", "지어낸 긴 설명을 여러 줄이 되도록 이어 적은 글입니다 " * 3,
         "띄어쓰기없이아주길게이어붙인낱말" * 3,
         "Supercalifragilisticexpialidocious" * 2]  # fmt: skip
VALUES = ["", "7", "1,234.5", "41~47", "123,456,789,012", "약 63"]
UNITS = ["", "%", "km", "지어낸 아주 긴 단위의 이름"]


def _random(kind, rng):
    text, value = (lambda: rng.choice(TEXTS)[:200]), rng.choice
    some = lambda: measure(value(VALUES), value(UNITS))  # noqa: E731
    if kind == "principle":
        return Principle(rows=[
            PrincipleRow(name=text(), note=text(), state=text(),
                         arrows=value(["none", "in", "out", "left", "right"]),
                         shape=value(["straight", "bent", "gap"]))
            for _ in range(rng.randint(0, 6))
        ])  # fmt: skip
    if kind == "before_after":
        side = lambda: Side(label=text(), measure=some(), lines=[text(), text()])  # noqa: E731
        return BeforeAfter(before=side(), after=side())
    if kind == "flow":
        steps = [FlowStep(label=text(), note=text(), measure=some())
                 for _ in range(rng.randint(0, 10))]  # fmt: skip
        return Flow(steps=steps)
    bars = [Bar(label=text(), note=text(), measure=some()) for _ in range(rng.randint(0, 12))]
    return Bars(bars=bars)


@pytest.mark.parametrize("kind", ["principle", "before_after", "flow", "bars"])
def test_nothing_overlaps_whatever_the_values_are(kind):
    rng = random.Random(147)
    for _ in range(150):
        check(draw(_random(kind, rng), width_of))
        if kind == "before_after":  # 월간의 어두운 상자 안
            check(draw(_random(kind, rng), width_of, 956))


def test_no_letter_is_dropped_when_lines_are_split():
    for text in TEXTS:
        lines = wrap(text, 200, lambda s: width_of(s, 22, 400))
        assert "".join(lines).replace(" ", "") == text.replace(" ", "")
        assert all(width_of(x, 22, 400) <= 200 for x in lines)


def _bars(*pairs):
    made = draw(Bars(bars=[Bar(label="이름", measure=measure(v, u)) for v, u in pairs]), width_of)
    return [s.width for s in made.shapes if isinstance(s, Box)]


def test_bars_are_as_long_as_their_values():
    assert _bars(("48", "%"), ("24", "%"), ("0", "%")) == [600, 300]
    assert _bars(("1,000", "km"), ("250", "km"))[1] * 4 == pytest.approx(
        _bars(("1,000", "km"), ("250", "km"))[0]
    )


@pytest.mark.parametrize("pairs", [
    (("50만", "㎡"), ("20", "만㎡")),
    (("1조 5,000억", "원"), ("6,000", "억원")),
    (("2", "조원"), ("8천억", "원")),
    (("3만 5천", "명"), ("1.4만", "명")),
    (("5백만", "원"), ("200", "만 원")),
])  # fmt: skip
def test_large_korean_numbers_are_as_long_as_their_values(pairs):
    long, short = _bars(*pairs)
    assert short / long == pytest.approx(0.4)
    d = Bars(bars=[Bar(label="이름", measure=measure(v, u)) for v, u in pairs])
    written = "".join(w.text for w in words(draw(d, width_of)))
    assert all(v in written for v, _ in pairs)  # 찍는 글은 자료 그대로


@pytest.mark.parametrize("pairs", [
    (("50만", "㎡"), ("20만", "명")),
    (("약 3만", "명"), ("2만", "명")),
    (("3만", "명 이상"), ("2만", "명")),
    (("최대 3만", "명"), ("2만", "명")),
    (("5억 3조", "원"), ("2억", "원")),
    (("48", "%"), ("24", "km")),  # 단위가 다르다
    (("48", "%"), ("12~36", "%")),  # 범위
    (("48", "%"), ("-5", "%")),
    (("없음", ""), ("3", "")),
    (("1,5", ""), ("3", "")),  # 쉼표가 세 자리마다가 아니다 — 15 로 읽지 않는다
    (("1234,567", ""), ("3", "")),
])  # fmt: skip
def test_values_that_cannot_be_compared_get_no_bars(pairs):
    assert _bars(*pairs) == []


def test_field_bars_keep_the_words_around_the_value():
    """ "약 15분" 과 "2분대" — 길이는 15 대 2, 글은 적힌 그대로."""
    bars = [
        Bar(label="지금", about="약", measure=measure("15", "분")),
        Bar(label="뒤", measure=measure("2", "분대"), strong=True),
    ]
    made = draw_field(Bars(bars=bars), width_of)
    now, after = (s for s in made.shapes if isinstance(s, Box))
    assert after.width / now.width == pytest.approx(2 / 15)
    assert (now.ink, after.ink) == ("calm", "accent")
    assert [w.text for w in words(made) if w.anchor == "start"] == ["약 15분", "2분대"]


def test_a_count_of_cars_is_not_a_loose_minute():
    assert _bars(("4", "대"), ("2", "대")) == [600, 300]
    assert _bars(("4", "대"), ("2", "분")) == []


def test_long_values_stay_inside_the_field_box():
    bars = [Bar(label="올해", measure=measure("8조 9,496", "억 원")) for _ in range(2)]
    made = draw_field(Bars(bars=bars), width_of)
    assert max(area(w)[2] for w in words(made)) <= made.width + 1
