"""도해의 배치 (ADR 0147) — 틀 네 가지의 글과 값을 놓을 자리를 셈한다. 순수 함수.

글의 폭은 부르는 쪽이 글꼴로 재어 준다(`TextWidth`). 칸보다 긴 글은 줄을 나누고 줄이 늘면 그림이
아래로 길어진다 — 글자를 줄이거나 자르지 않고, 어떤 값을 넣어도 겹치지 않는다. 길어진 그림이
쪽을 넘는지는 인쇄가 잰다. 폭은 1040 이고, 전후 비교만 놓일 상자의 폭에 맞춘다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from rra.domain.models.periodical_diagram import (
    Bars,
    BeforeAfter,
    Diagram,
    Flow,
    Principle,
    PrincipleRow,
    Side,
)
from rra.domain.rules.periodical_values import amount

WIDTH = 1040.0
# 색 묶음의 이름 — 작은 글에는 `_text` 를 쓴다. ground 는 그림이 놓인 바탕
Ink = Literal[
    "ink",
    "body",
    "muted",
    "accent",
    "accent_text",
    "second",
    "second_text",
    "line",
    "soft",
    "ground",
    "calm",
]
Anchor = Literal["start", "middle", "end"]
# (글, 글자 크기, 굵기, 명조인가) → 폭
TextWidth = Callable[[str, float, int, bool], float]


@dataclass(frozen=True)
class Words:
    x: float
    y: float  # 글의 밑줄
    text: str
    size: float
    weight: int
    ink: Ink
    anchor: Anchor = "start"
    serif: bool = False
    spacing: float = 0  # 글자 사이


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float
    ink: Ink
    radius: float = 0
    outline: bool = False  # 속을 비우고 테두리만


@dataclass(frozen=True)
class Stroke:
    path: str
    ink: Ink
    width: float
    opacity: float = 1


@dataclass(frozen=True)
class Head:
    """화살촉 — 속을 채운 세모."""

    path: str
    ink: Ink


@dataclass(frozen=True)
class Drawing:
    height: float
    shapes: tuple[Words | Box | Stroke | Head, ...]
    width: float = WIDTH


def draw(diagram: Diagram, width_of: TextWidth, width: float = WIDTH) -> Drawing:
    """`width` 는 전후 비교에만 쓴다. 나머지 틀은 1040 자리에서 그린다."""
    pen = _Pen(width_of)
    if isinstance(diagram, BeforeAfter):
        height = _before_after(pen, diagram, width)
        return Drawing(height, tuple(pen.shapes), width)
    if isinstance(diagram, Principle):
        height = _principle(pen, diagram.rows)
    elif isinstance(diagram, Flow):
        height = _flow(pen, diagram)
    else:
        height = _bars(pen, diagram)
    return Drawing(height, tuple(pen.shapes))


def draw_field(diagram: Diagram, width_of: TextWidth, *, low: bool = False) -> Drawing:
    """분야 쪽의 상자 안 — 막대는 견본의 분야 쪽 배치로, 나머지는 같은 틀로.
    `low` 는 연구 칸이 있는 쪽의 낮은 막대."""
    if not isinstance(diagram, Bars):
        wide = _FIELD_WIDTH if isinstance(diagram, BeforeAfter) else WIDTH
        return draw(diagram, width_of, wide)
    pen = _Pen(width_of)
    place = _LOW_BARS if low else _FIELD_BARS
    return Drawing(_bars(pen, diagram, place), tuple(pen.shapes), place.width)


def wrap(text: str, room: float, width: Callable[[str], float]) -> list[str]:
    """낱말 사이에서 줄을 나눈다. 한 낱말이 칸보다 길면 글자 사이에서 나눈다."""
    lines: list[str] = []
    now = ""
    for word in text.split():
        joined = f"{now} {word}" if now else word
        if width(joined) <= room:
            now = joined
            continue
        if now:
            lines.append(now)
        while len(word) > 1 and width(word) > room:
            cut = len(word) - 1
            while cut > 1 and width(word[:cut]) > room:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        now = word
    return [*lines, now] if now else lines


class _Pen:
    def __init__(self, width_of: TextWidth):
        self.width_of = width_of
        self.shapes: list[Words | Box | Stroke | Head] = []

    def lines(self, text: str, room: float, size: float, weight: int, serif: bool = False,
              ) -> list[str]:  # fmt: skip
        return wrap(text, room, lambda s: self.width_of(s, size, weight, serif))

    def write(self, lines: Sequence[str], x: float, y: float, step: float, size: float,
              weight: int, ink: Ink, anchor: Anchor = "start", serif: bool = False,
              ) -> float:  # fmt: skip
        """첫 줄의 밑줄이 `y`. 다음 줄이 올 자리를 돌려준다."""
        for line in lines:
            self.shapes.append(Words(x, y, line, size, weight, ink, anchor, serif))
            y += step
        return y

    def arrow(self, start: float, tip: float, y: float, ink: Ink, width: float = 4) -> None:
        way = 1 if tip > start else -1
        base = tip - 17 * way
        self.shapes.append(Stroke(f"M{start:g} {y:g} H{base:g}", ink, width))
        self.shapes.append(Head(f"M{base:g} {y - 9:g} L{tip:g} {y:g} L{base:g} {y + 9:g} Z", ink))


# ── 원리: 상태마다 한 줄 (견본 3쪽의 레일 그림) ───────────────
_TONE: dict[str, tuple[Ink, Ink]] = {  # (도형, 글)
    "neutral": ("ink", "ink"),
    "warm": ("accent", "accent_text"),
    "cool": ("second", "second_text"),
}
_NAME_ROOM, _MIDDLE = 236.0, 630.0
_TIE = 34.0  # 침목 길이의 절반
_HEADED, _PLAIN = 163.0, 170.0  # 줄과 줄 사이 — 위에 글·화살표가 있는 줄과 없는 줄
_STATE_ROOM = {"in": 404.0, "out": 450.0, "none": 740.0, "left": 404.0, "right": 404.0}
_ARROWS = {
    "in": ((270.0, 417.0), (990.0, 843.0)),
    "out": ((400.0, 273.0), (860.0, 987.0)),
    "left": ((417.0, 270.0), (990.0, 843.0)),
    "right": ((270.0, 417.0), (843.0, 990.0)),
    "none": (),
}


def _rail(shape: str, y: float) -> str:
    if shape == "bent":
        up, down = y - 25, y + 25
        return (
            f"M250 {y:g} H470 C530 {y:g} 545 {up:g} 590 {up:g} C635 {up:g} 645 {down:g} "
            f"690 {down:g} C735 {down:g} 745 {y:g} 800 {y:g} H1010"
        )
    if shape == "gap":
        return f"M250 {y:g} H618 M642 {y:g} H1010"
    return f"M250 {y:g} H1010"


def _principle(pen: _Pen, rows: Sequence[PrincipleRow]) -> float:
    y = bottom = 0.0
    for n, row in enumerate(rows):
        ink, letters = _TONE[row.tone]
        name = pen.lines(row.name, _NAME_ROOM, 31, 800)
        note = pen.lines(row.note, _NAME_ROOM, 22, 400)
        state = pen.lines(row.state, _STATE_ROOM[row.arrows], 23, 700)
        words = 38 * len(name) + 30 * len(note)
        headed = bool(state) or row.arrows != "none"
        above = 74 + 30 * max(len(state) - 1, 0) if headed else _TIE
        above, below = max(above, words / 2), max(_TIE, words / 2 + 4)
        at = max(above, 92 if headed else 58) if n == 0 else y + (_HEADED if headed else _PLAIN)
        y = max(at, bottom + 24 + above) if n else at
        first = y - 4 - (words - 68) / 2
        after = pen.write(name, 0, first, 38, 31, 800, letters)
        pen.write(note, 0, after - 4 if name else first, 30, 22, 400, "muted")
        for i in range(20):
            pen.shapes.append(Box(256 + 38.6 * i, y - _TIE, 17, 2 * _TIE, "soft", 2))
        rail = _rail(row.shape, y)
        pen.shapes += [Stroke(rail, ink, 13), Stroke(rail, "ground", 2.5, 0.75)]
        for start, tip in _ARROWS[row.arrows]:
            pen.arrow(start, tip, y - 58, ink)
        pen.write(state, _MIDDLE, y - 50 - 30 * (len(state) - 1), 30, 23, 700, letters, "middle")
        bottom = y + below
    return max(y + 75, bottom + 12) if rows else 0.0


# ── 전후 비교 ─────────────────────────────────────────────
def _word_boxes(pen: _Pen, d: BeforeAfter, width: float) -> float:
    """값이 없는 전후 비교 — 이름을 크게 쓴 두 칸과 그 사이의 화살표."""
    wide = (width - _MIDST) / 2
    made = [
        (
            pen.lines(s.label, wide - 48, 34, 900, True),
            [x for line in s.lines for x in pen.lines(line, wide - 48, 22, 400)],
        )
        for s in (d.before, d.after)
    ]
    tall = max(62 + 42 * len(name) + 32 * len(notes) for name, notes in made)
    places: tuple[tuple[float, Ink], ...] = ((0.0, "muted"), (width - wide, "accent"))
    for (name, notes), (x, ink) in zip(made, places, strict=True):
        pen.shapes.append(Box(x, 0, wide, tall, "line", 4, True))
        pen.shapes.append(Box(x, 0, wide, 6, ink))
        y = pen.write(name, x + wide / 2, 56, 42, 34, 900, "ink", "middle", serif=True)
        pen.write(notes, x + wide / 2, y, 32, 22, 400, "body", "middle")
    pen.arrow(width / 2 - 26, width / 2 + 26, tall / 2, "accent", 6)
    return tall + 3


def _before_after(pen: _Pen, d: BeforeAfter, width: float) -> float:
    if not (d.before.measure.value or d.after.measure.value):
        return _word_boxes(pen, d, width)
    room = (width - _MIDST) / 2
    made = [_side(pen, side, room) for side in (d.before, d.after)]
    tall = max(big for big, _ in made)
    ends = []
    places: tuple[tuple[float, Ink], ...] = ((room / 2, "ink"), (width - room / 2, "accent"))
    for (_, parts), (centre, ink) in zip(made, places, strict=True):
        ends.append(_write_side(pen, parts, centre, tall, ink))
    if tall:
        pen.arrow(width / 2 - 24, width / 2 + 24, tall / 2 + 4, "accent", 5)
    return max(ends)


@dataclass(frozen=True)
class _SideText:
    values: list[str]
    about: str  # 첫 값 줄 앞의 "약"
    unit: str  # 마지막 값 줄에 붙는 단위
    units: list[str]  # 옆에 붙지 못한 단위의 줄
    label: list[str]
    lines: list[str]


_VALUE, _UNIT, _TIGHT, _MIDST = 104.0, 44.0, -5.0, 70.0


def _value_width(pen: _Pen, text: str) -> float:
    return pen.width_of(text, _VALUE, 900, True) + _TIGHT * len(text)


def _side(pen: _Pen, side: Side, room: float) -> tuple[float, _SideText]:
    about = side.about if side.measure.value else ""
    first = pen.width_of(about, _UNIT, 900, True) + 8 if about else 0
    values = wrap(side.measure.value, room - first, lambda s: _value_width(pen, s))
    unit = side.measure.unit if values else ""
    both = _value_width(pen, values[-1]) if values else 0
    beside = first + both + 4 + pen.width_of(unit, _UNIT, 900, True) <= room
    units = [] if beside else pen.lines(unit, room, _UNIT, 900, True)
    label = pen.lines(side.label, room, 22, 400)
    lines = [x for line in side.lines for x in pen.lines(line, room, 20, 400)]
    height = 114.0 * len(values) + 56.0 * len(units)
    return height, _SideText(values, about, unit if beside else "", units, label, lines)


def _write_side(pen: _Pen, t: _SideText, centre: float, tall: float, ink: Ink) -> float:
    y = 101.0
    for n, line in enumerate(t.values):
        last = n == len(t.values) - 1 and t.unit
        wide = _value_width(pen, line)
        extra = 4 + pen.width_of(t.unit, _UNIT, 900, True) if last else 0
        ahead = pen.width_of(t.about, _UNIT, 900, True) + 8 if t.about and n == 0 else 0
        left = centre - (ahead + wide + extra) / 2 + ahead
        if ahead:
            pen.write([t.about], left - ahead, y, 0, _UNIT, 900, ink, serif=True)
        pen.shapes.append(Words(left, y, line, _VALUE, 900, ink, serif=True, spacing=_TIGHT))
        if last:
            pen.write([t.unit], left + wide + 4, y, 0, _UNIT, 900, ink, serif=True)
        y += 114
    pen.write(t.units, centre, y - 48, 56, _UNIT, 900, ink, "middle", serif=True)
    y = pen.write(t.label, centre, tall + 26, 32, 22, 400, "body", "middle")
    return pen.write(t.lines, centre, y, 30, 20, 400, "muted", "middle") - 24


# ── 흐름 ──────────────────────────────────────────────────
_GAP, _PER_ROW = 46.0, 5


def _flow(pen: _Pen, d: Flow) -> float:
    rows = [d.steps[i : i + _PER_ROW] for i in range(0, len(d.steps), _PER_ROW)]
    # 여러 줄이면 줄마다 같은 폭을 쓴다 — 마지막 줄의 칸이 커지지 않게
    count = max((len(r) for r in rows), default=1)
    wide = (WIDTH - _GAP * (count - 1)) / count
    top, number = 0.0, 0
    for n, row in enumerate(rows):
        if n:
            pen.arrow(0, 40, top + 20, "accent")
            top += 48
        made = []
        for step in row:
            number += 1
            room = wide - 40
            made.append((
                number,
                pen.lines(step.label, room, 27, 800),
                pen.lines(step.measure.text, room, 34, 900, True),
                pen.lines(step.note, room, 21, 400),
            ))  # fmt: skip
        tall = max(76 + 36 * len(a) + 46 * len(b) + 30 * len(c) + 16 for _, a, b, c in made)
        for i, (order, label, value, note) in enumerate(made):
            x = i * (wide + _GAP)
            pen.shapes.append(Box(x, top, wide, tall, "line", 4, True))
            pen.shapes.append(Box(x, top, wide, 6, "accent"))
            pen.write([str(order)], x + 20, top + 50, 0, 32, 900, "accent", serif=True)
            y = pen.write(label, x + 20, top + 92, 36, 27, 800, "ink")
            if value:
                y = pen.write(value, x + 20, y + 6, 46, 34, 900, "accent", serif=True) - 14
            pen.write(note, x + 20, y, 30, 21, 400, "body")
            if i:
                pen.arrow(x - _GAP + 7, x - 7, top + tall / 2, "accent")
        top += tall + 24
    return max(top - 24 + 3, 0.0)


# ── 막대 ──────────────────────────────────────────────────
@dataclass(frozen=True)
class _BarPlace:
    """막대의 자리와 크기."""

    width: float
    label: float  # 이름의 오른쪽 끝
    left: float
    room: float  # 가장 긴 막대
    high: float
    gap: float
    name_size: float
    value_size: float
    plain: Ink  # 강조하지 않는 막대
    close: bool = False  # "3,333명" 처럼 우리말 단위를 붙인다


_BARS = _BarPlace(WIDTH, 330.0, 354.0, 600.0, 54.0, 27.0, 25, 28, "second")
_FIELD_WIDTH = 982.0
_FIELD_BARS = _BarPlace(_FIELD_WIDTH, 210.0, 232.0, 530.0, 58.0, 26.0, 24, 27, "calm", True)
_LOW_BARS = _BarPlace(990.0, 210.0, 232.0, 530.0, 38.0, 12.0, 23, 27, "calm", True)
_KOREAN = re.compile("[가-힣]")


def _lengths(d: Bars) -> list[float] | None:
    """막대마다의 크기. 바탕 단위가 다르거나 한 수가 아닌 값이 섞이면 견줄 수 없다 — None."""
    amounts = [a for b in d.bars if (a := amount(b.measure))]
    units = {unit for _, unit in amounts}
    # "7분대" 는 7분부터 8분 전까지다 — 다른 막대가 "분" 이면 7분의 길이로 그리고 글은 그대로 적는다
    bases = {u[:-1] if u.endswith("대") and u[:-1] in units else u for u in units}
    if len(amounts) != len(d.bars) or len(bases) != 1:
        return None
    return [n for n, _ in amounts]


def drawable(d: Bars) -> bool:
    """막대가 그려지는가 — 아니면 값의 글만 남아 틀이 빈다."""
    return any(_lengths(d) or ())


def _bars(pen: _Pen, d: Bars, place: _BarPlace = _BARS) -> float:
    amounts = _lengths(d) or [0.0] * len(d.bars)  # 견줄 수 없으면 값의 글만 적는다
    most = max(amounts, default=0.0)
    texts = [
        f"{b.about if b.measure.value else ''} "
        f"{_value_text(b.measure.value, b.measure.unit, place.close)}".strip()
        for b in d.bars
    ]
    longest = max((pen.width_of(t, place.value_size, 700, False) for t in texts), default=0.0)
    # 브라우저가 잰 글 폭은 글꼴 표의 것보다 조금 넓다 — 여유가 없으면 1~2px 넘친다
    room = max(min(place.room, place.width - place.left - 14 - 1.05 * longest), 200.0)
    y = 0.0
    for bar, size, text in zip(d.bars, amounts, texts, strict=True):
        label = pen.lines(bar.label, place.label, place.name_size, 700)
        long = room * size / most if most else 0.0
        at = place.left + (long + 14 if long else 0)
        value = pen.lines(text, place.width - at, place.value_size, 700)
        note = pen.lines(bar.note, place.label, 18, 400)
        words = 34.0 * len(label) + 24.0 * len(note)
        tall = max(place.high, words, 38.0 * len(value))
        middle = y + tall / 2
        at_note = pen.write(label, place.label, middle - words / 2 + 26, 34, place.name_size, 700,
                            "ink", "end")  # fmt: skip
        pen.write(note, place.label, at_note - 8, 24, 18, 400, "muted", "end")
        if long:
            ink: Ink = "accent" if bar.strong else place.plain
            pen.shapes.append(Box(place.left, middle - place.high / 2, long, place.high, ink))
        pen.write(value, at, middle + 10 - 19 * (len(value) - 1), 38, place.value_size, 700, "ink")
        y += tall + place.gap
    return max(y - place.gap, 0.0)


def _value_text(value: str, unit: str, close: bool = False) -> str:
    if unit in ("%", "℃") or (close and value[-1:].isdigit() and _KOREAN.match(unit)):
        return f"{value}{unit}"
    return f"{value} {unit}".strip()
