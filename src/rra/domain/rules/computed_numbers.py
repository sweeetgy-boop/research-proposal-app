"""자료의 두 수로 셈한 값인가 (ADR 0137) — 순수 함수. AI 에 묻지 않는다.

같은 단위의 두 수의 차이·합·비율만 본다. 반올림은 문장이 적은 자리까지만 받는다("약 1.4배" 는 1.35
이상 1.45 미만). 셋 이상을 엮은 셈이나 단위가 다른 셈은 확인할 수 없다.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from fractions import Fraction

from rra.domain.rules import edit_measures, number_conflicts, number_words
from rra.domain.rules.edit_measures import Measure

# 셈의 대상이 아닌 수 — 차례·해·때를 가리킬 뿐이다
_NAMES = frozenset(("year", "월", "ord", "시", "분수", "단계", "등급", "호선", "주기", "분기"))


def _step(m: Measure) -> Fraction:
    """적은 수의 끝자리 하나 — "1.4" 는 0.1, "57" 은 1."""
    n, unit = abs(m.raw), Fraction(1)
    while n % unit:
        unit /= 10
        if unit < Fraction(1, 10**6):
            break
    return unit


def _rounds(exact: Fraction, m: Measure) -> bool:
    """정확한 값을 적은 자리에서 반올림한 것인가."""
    half = _step(m) / 2
    return m.raw - half <= exact < m.raw + half


def _usable(m: Measure) -> bool:
    return m.unit not in _NAMES and m.value > 0


def _scale(m: Measure) -> Fraction:
    return m.value / m.raw if m.raw else Fraction(1)


def explains(m: Measure, a: Measure, b: Measure) -> bool:
    """m 이 a 와 b 로 셈한 값인가. a 와 b 는 같은 단위·같은 주기의 다른 수다."""
    if not (_usable(m) and _usable(a) and _usable(b)) or a.value == b.value:
        return False
    if not edit_measures.same_unit(a.unit, b.unit) or a.per != b.per or not a.unit:
        return False
    big, small = max(a.value, b.value), min(a.value, b.value)
    if m.unit == "pct" and not m.per:  # 비율·증감률. 두 비율의 차이는 %p 로 적어야 한다
        if a.unit == "pct":
            return False
        ratios = (small / big, big / small, (big - small) / big, (big - small) / small)
        return any(_rounds(r * 100, m) for r in ratios)
    if m.unit == "배":
        return a.unit != "배" and any(_rounds(r, m) for r in (big / small, small / big))
    if m.unit == "pp":
        return a.unit == "pct" and big - small == m.value
    if m.unit == "pct" or not edit_measures.same_unit(m.unit, a.unit) or m.per != a.per:
        return False
    scale = _scale(m)
    return any(_rounds(v / scale, m) if m.raw.denominator != 1 or v.denominator != 1
               else v == m.value for v in (big - small, big + small))  # fmt: skip


FEW = 4  # 한 자리에 같은 단위의 수가 이보다 많으면 우연히 맞는 짝이 흔하다

Found = tuple[Measure, Measure, Measure]  # (셈한 수, 바탕의 두 수)


def found(text: str, allowed: Sequence[str]) -> list[Found]:
    """자료에 없는 수 가운데 자료의 두 수로 셈한 것. 두 수는 한 문장, 한 조각, 전체의 차례로 찾고,
    그 문장이 바탕의 수를 하나도 말하지 않았으면 수가 몇 없는 자리에서만 믿는다."""
    here = number_words.measures(text)
    if not here:
        return []
    rows = [[number_words.measures(s) for s in number_conflicts.SENTENCE_GAP.split(t)]
            for t in allowed]  # fmt: skip
    whole = [[m for row in part for m in row] for part in rows]
    places = [*(row for part in rows for row in part), *whole, [m for part in whole for m in part]]
    known = {(m.value, m.unit) for m in places[-1]}
    said = {(m.value, m.unit) for m in here}
    out: list[Found] = []
    for m in here:
        if (m.value, m.unit) in known or not _usable(m):
            continue
        if (two := source_of(m, places, said)) is not None:
            out.append((m, *two))
    return out


def without(text: str, computed: Sequence[Found]) -> str:
    """셈한 수를 뺀 글 — 나머지를 여느 때처럼 검사한다."""
    for m, _, _ in sorted(computed, key=lambda f: -f[0].start):
        text = f"{text[: m.start]} {text[m.end :]}"
    return text


def source_of(
    m: Measure, places: Sequence[Sequence[Measure]], said: Collection[tuple[Fraction, str]]
) -> tuple[Measure, Measure] | None:
    """m 을 셈할 수 있는 두 수."""
    for place in places:
        rows = list({(k.value, k.unit, k.per): k for k in place if _usable(k)}.values())
        for i, a in enumerate(rows):
            for b in rows[i + 1 :]:
                if not explains(m, a, b):
                    continue
                told = any((k.value, k.unit) in said for k in (a, b))
                if told or sum(edit_measures.same_unit(k.unit, a.unit) for k in rows) <= FEW:
                    return a, b
    return None


def derived(text: str, lost: str, chosen: str) -> Iterator[str]:
    """고르지 않은 값으로는 셈이 맞고 고른 값으로는 맞지 않는 수 — "18곳 가운데 … 나머지 7곳" 의
    "7곳"(11 을 골랐다가 9 로 바꾸었으면 9 여야 한다)."""
    was, now = number_words.measures(lost)[:1], number_words.measures(chosen)[:1]
    if not was or not now:
        return
    here = number_words.measures(text)
    floor = max(was[0].value, now[0].value)
    wholes = [w for w in here if w.value > floor and _like(w, was[0])]
    if not wholes:
        return
    for m in here:
        fits = any(
            w is not m and w.value != m.value and _part(m, w, was[0]) and not _part(m, w, now[0])
            for w in wholes
        )
        if fits and not any(number_conflicts.has(m.shown, v) for v in (lost, chosen)):
            yield m.shown


def _like(whole: Measure, part: Measure) -> bool:
    return edit_measures.same_unit(whole.unit, part.unit) or not part.unit


def _part(m: Measure, whole: Measure, part: Measure) -> bool:
    """m 이 전체에서 그 부분을 뺀 나머지이거나, 전체에서 그 부분(이나 나머지)의 비율인가."""
    rest = whole.value - part.value
    if m.unit == "pct":
        return any(_rounds(v / whole.value * 100, m) for v in (part.value, rest))
    return edit_measures.same_unit(m.unit, whole.unit) and m.value == rest
