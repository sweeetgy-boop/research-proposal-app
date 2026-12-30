"""자료의 두 수로 셈한 값인가 (ADR 0137) — 순수 함수. AI 에 묻지 않는다.

보는 셈: 같은 단위의 두 수의 차이·합·비율, 전체의 몇 %, 하나마다의 값 × 양, 두 변의 넓이, 같은
잦기를 달리 적은 것("분기마다 한 번" ↔ "1년에 네 번"), 비율이 그 말에 맞는가("절반 이상"). 반올림은
문장이 적은 자리까지만 받는다("약 1.4배" 는 1.35 이상 1.45 미만). 셋 이상을 엮은 셈은 보지 않는다.

맞는 셈이 그 셈을 뜻하지는 않는다 — 우연히 맞을 수 있으므로 언제나 표시와 함께 남긴다.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterator, Sequence
from dataclasses import replace
from fractions import Fraction

from rra.domain.rules import edit_measures, number_conflicts, number_words
from rra.domain.rules import invented_claims as claims
from rra.domain.rules.edit_measures import Measure

# 셈의 대상이 아닌 수 — 차례·해·때를 가리킬 뿐이다
_NAMES = frozenset(("year", "월", "ord", "시", "분수", "단계", "등급", "호선", "주기", "분기"))


# 온도·소리의 크기 — 뺄 수는 있어도 더하거나 나누거나 비율을 곱할 수는 없다
_LEVELS = frozenset(("도", "°C", "°F", "K", "°", "dB"))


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
    """m 이 a 와 b 로 셈한 값인가 — 단위가 같은 두 수의 차이·합·비율, 전체와 비율의 곱. 주기는
    한쪽에만 적힐 때가 많다("하루 70상자 가운데 50상자")."""
    if not (_usable(m) and _usable(a) and _usable(b)):
        return False
    pers = {a.per, b.per} - {""}
    if len(pers) > 1 or m.per and m.per not in pers:
        return False
    if (a.unit == "pct") != (b.unit == "pct"):
        whole, rate = (b, a) if a.unit == "pct" else (a, b)
        return _part_of(m, whole, rate)
    if a.value == b.value or not a.unit or not edit_measures.same_unit(a.unit, b.unit):
        return False
    big, small = max(a.value, b.value), min(a.value, b.value)
    if a.unit in _LEVELS:
        return edit_measures.same_unit(m.unit, a.unit) and _equals(big - small, m)
    if m.unit == "pct" and not m.per:  # 비율·증감률. 두 비율의 차이는 %p 로 적어야 한다
        if a.unit == "pct":
            return False
        ratios = (small / big, big / small, (big - small) / big, (big - small) / small)
        return any(_rounds(r * 100, m) for r in ratios)
    if m.unit == "배":
        return a.unit != "배" and any(_rounds(r, m) for r in (big / small, small / big))
    if m.unit == "pp":
        return a.unit == "pct" and big - small == m.value
    if m.unit == "pct" or not edit_measures.same_unit(m.unit, a.unit):
        return False
    return any(_equals(v, m) for v in (big - small, big + small))


def _equals(exact: Fraction, m: Measure) -> bool:
    exact /= _scale(m)
    if m.raw.denominator != 1 or exact.denominator != 1:
        return _rounds(exact, m)
    return exact == m.raw


def _part_of(m: Measure, whole: Measure, rate: Measure) -> bool:
    """전체에 비율을 곱한 값 — "900명의 30%" 는 270명, "6시간의 절반" 은 3시간."""
    if m.unit in ("pct", "pp", "배", *_LEVELS) or not whole.unit or not 0 < rate.value < 100:
        return False
    same = edit_measures.same_unit(m.unit, whole.unit)
    return same and _equals(whole.value * rate.value / 100, m)


# ── 단위가 다른 곱 ─────────────────────────────────────────
_EACH = re.compile(r"\s*(?:에|당|마다)\s*(?:약|평균|각각)?\s*")
_ONE_EACH = re.compile(r"(?<![가-힣])(개|대|명|곳|건|회)당\s*(?:약|평균|각각)?\s*$")
# "등 하나에 18만 원" — 무엇을 세는 말이든 그 하나다
_THE_ONE = re.compile(r"(?<=\s)하나(?:에|당|마다)\s*(?:약|평균|각각)?\s*$")
_COUNTS = {"개": "개", "대": "대", "명": "명", "곳": "곳", "건": "건", "회": "회"}
_SIDE = re.compile(r"(?:폭|너비|가로|세로|길이|높이)[은는이가]?\s*(?:약|각각|모두)?\s*$")
_PER_SECONDS = {"hour": 3600, "day": 86400, "week": 604800}


def _each(text: str, found: Sequence[Measure]) -> list[tuple[Measure, Fraction, str]]:
    """하나마다의 값 — (값, 바탕의 크기, 바탕의 단위). "1m에 5만 원"·"대당 2만 원"·"하루 90개"."""
    out = []
    for i, a in enumerate(found):
        before = found[i - 1] if i else None
        if before is not None and _EACH.fullmatch(text, before.end, a.start) and before.unit:
            if before.unit != a.unit and before.value > 0:
                out.append((a, before.value, before.unit))
        elif m := _ONE_EACH.search(text, max(0, a.start - 12), a.start):
            out.append((a, Fraction(1), _COUNTS[m[1]]))
        elif _THE_ONE.search(text, max(0, a.start - 12), a.start):
            out.append((a, Fraction(1), ""))
        elif a.per in _PER_SECONDS:
            out.append((a, Fraction(_PER_SECONDS[a.per]), "time"))
    return out


def _product(m: Measure, text: str) -> tuple[Measure, Measure] | None:
    """값 하나에 그 바탕과 같은 단위의 양을 곱한 것, 또는 두 변을 곱한 넓이."""
    found = _read(text)
    for a, size, unit in _each(text, found):
        if m.unit != a.unit or m.per or a.unit in ("pct", "pp", "배"):
            continue
        for b in found:
            counts = b.unit in _COUNTS.values() or b.unit.startswith("#")
            if b is a or b.per or b.value == size or (b.unit != unit if unit else not counts):
                continue
            if _equals(a.value * b.value / size, m):
                return a, b
    if m.unit == "area":
        sides = [k for k in found if k.unit == "length" and _SIDE.search(text, 0, k.start)]
        for i, a in enumerate(sides):
            for b in sides[i + 1 :]:
                if _equals(a.value * b.value, m):
                    return a, b
    return None


# (큰 주기, 작은 주기) → 큰 것에 작은 것이 몇 번 드는가
_WITHIN = {("year", "month"): 12, ("year", "quarter"): 4, ("year", "half"): 2, ("half", "month"): 6,
           ("quarter", "month"): 3, ("week", "day"): 7, ("day", "hour"): 24}  # fmt: skip


def _per_other(m: Measure, text: str) -> tuple[Measure, Measure] | None:
    """주기를 바꾸어 고르게 나눈 값 — "연간 1,200명" 을 "한 달에 100명" 으로."""
    for a in _read(text) if m.per else ():
        if not edit_measures.same_unit(a.unit, m.unit) or a.unit in ("pct", "pp", *_LEVELS):
            continue
        if (n := _WITHIN.get((a.per, m.per))) and _equals(a.value / n, m):
            return a, a
        if (n := _WITHIN.get((m.per, a.per))) and _equals(a.value * n, m):
            return a, a
    return None


# ── 자주 하는 정도 ─────────────────────────────────────────
_MONTHS = {"year": 12, "half": 6, "quarter": 3, "month": 1}
_DAYS = {"week": 7, "day": 1}
_EVERY = tuple(
    (re.compile(pattern), name)
    for name, pattern in (
        ("year", r"매년|해마다"), ("half", r"매\s*반기|반기(?:마다|별로?)"),
        ("quarter", r"매\s*분기|분기(?:마다|별로?)"), ("month", r"매월|매달|달마다"),
        ("week", r"매주|주마다"), ("day", r"매일"),
    )
)  # fmt: skip
_TIMES = re.compile(r"\s*(?:마다|에)\s*")

Often = tuple[tuple[str, Fraction], Measure]


def _rate(count: Fraction, name: str) -> tuple[str, Fraction]:
    if name in _MONTHS:
        return "month", count / _MONTHS[name]
    return "day", count / _DAYS[name]


def often(text: str) -> list[Often]:
    """ "분기마다 한 번"·"1년에 네 번"·"3개월마다" — 한 달이나 하루에 몇 번인가."""
    found = number_words.measures(text)
    out: list[Often] = []
    for i, m in enumerate(found):
        if m.unit == "회" and (m.per in _MONTHS or m.per in _DAYS):
            out.append((_rate(m.raw, m.per), m))
        elif m.unit in ("month", "time") and m.value > 0 and (at := _TIMES.match(text, m.end)):
            size = m.value if m.unit == "month" else m.value / 86400
            kind = "month" if m.unit == "month" else "day"
            after = found[i + 1] if i + 1 < len(found) else None
            if after is not None and after.unit == "회" and after.start == at.end():
                out.append(
                    (
                        (kind, after.raw / size),
                        _joined(text, m.start, after.end, after.raw, kind, size),
                    )
                )
            elif "마다" in at[0]:
                out.append(
                    ((kind, 1 / size), _joined(text, m.start, at.end(), Fraction(1), kind, size))
                )
    taken = [(m.start, m.end) for _, m in out]
    for pattern, name in _EVERY:
        for hit in pattern.finditer(text):
            if not any(a <= hit.start() < b for a, b in taken):
                one = Fraction(1)
                said = Measure(one, "회", name, one, hit[0], hit.start(), hit.end())
                out.append((_rate(one, name), said))
    return out


_CYCLES = {("month", 12): "year", ("month", 6): "half", ("month", 3): "quarter",
           ("month", 1): "month", ("day", 7): "week", ("day", 1): "day"}  # fmt: skip


def _joined(text: str, start: int, end: int, count: Fraction, kind: str, size: Fraction) -> Measure:
    per = _CYCLES.get((kind, size), f"{size}{kind}")
    return Measure(count, "회", per, count, text[start:end].strip(), start, end)


def rewritten(found: Found) -> bool:
    """셈한 것이 아니라 같은 수를 달리 적었을 뿐인가 — "매주 두 차례" 와 "한 주에 두 번"."""
    m, a, _ = found
    return m.unit == a.unit == "회" and (m.raw, m.per) == (a.raw, a.per)


# ── 전체의 얼마 ────────────────────────────────────────────
_OVER = r"(?:\s*이상|[을이]?\s*(?:넘|웃[도돌])|\s*초과)"
_UNDER = r"(?:\s*(?:미만|이하)|에\s*(?:못\s*미|미치지\s*못)|[을도]?\s*(?:안\s*되|밑[도돌]))"
_SHARE = re.compile(
    rf"(?:(?P<half>절반|과반(?:수)?)|(?P<low>\d{{1,2}})\s*분의\s*(?P<top>\d{{1,2}}))"
    rf"(?:(?P<over>{_OVER})|(?P<under>{_UNDER}))?"
)
# "10명 중 7명 이상"·"열 곳 가운데 세 곳꼴"
_IN_TEN = re.compile(
    rf"(?P<low>10|100)\s*(?P<unit>명|곳|개|대|건)\s*(?:중|가운데)\s*(?P<top>\d{{1,2}})\s*(?P=unit)"
    rf"(?:(?P<over>{_OVER})|(?P<under>{_UNDER})|\s*(?P<near>꼴|정도))"
)


NEAR = Fraction(1, 20)  # "열에 일곱꼴" 은 65~75%


def _ratios(place: str) -> list[tuple[Fraction, Measure, Measure]]:
    """한 문장에서 전체와 부분으로 적은 수의 비율("50명 중 32명"), 또는 적힌 비율."""
    out = []
    found = _read(place)
    for i, a in enumerate(found):
        if a.unit == "pct" and 0 < a.value < 100:
            out.append((a.value / 100, a, a))
        for b in found[i + 1 :]:
            if not a.unit or not edit_measures.same_unit(a.unit, b.unit) or not _usable(b):
                continue
            if a.value > b.value and _AMONG.match(place, a.end):
                out.append((b.value / a.value, a, b))
            break
    return out


_AMONG = re.compile(
    r"\s*(?:[가-힣]+\s+)?(?:의|(?:가운데|중)(?:에서|에|의)?[는도만]?)(?![가-힣])|\s*의\s"
    r"|\s*(?:에게|한테|[을를에]\s*(?:조사|점검|살[펴핀]|대상|물))"
)


def _shares(text: str, sentences: Sequence[str]) -> list[Found]:
    """ "절반 이상"·"3분의 1이 넘는" — 자료의 비율이 그 말에 맞는가."""
    out: list[Found] = []
    for m in (*_SHARE.finditer(text), *_IN_TEN.finditer(text)):
        said = m.groupdict()
        half, near = said.get("half") or "", said.get("near")
        want = Fraction(1, 2) if half else Fraction(int(m["top"]), int(m["low"]) or 1)
        over = m["over"] or half.startswith("과반")
        if not over and not m["under"] and not near:
            continue
        for s in sentences:
            fits = [
                r
                for r in _ratios(s)
                if (abs(r[0] - want) <= NEAR if near else r[0] >= want if over else r[0] <= want)
            ]
            if fits:
                shown = Measure(want, "분수", "", want, m[0], m.start(), m.end())
                out.append((shown, fits[0][1], fits[0][2]))
                break
    return out


# ── 단위를 모르는 수 ───────────────────────────────────────
_NOUN = re.compile(r"([가-힣]{1,6})")
_NOT_NOUN = frozenset(
    "은 는 이 가 을 를 의 에 와 과 도 로 만 나 며 고 다 인 임 중 씩 여 약 및".split()
)
_NOUN_END = re.compile(r"(?:이었다|였다|이다|이며|이고|입니다|씩|들|만|뿐)$")


def _read(text: str) -> list[Measure]:
    """글의 수 — 모르는 단위("70상자")는 붙여 쓴 말을 단위로, 분수("4분의 1")는 비율로 본다."""
    out = []
    for m in number_words.measures(text):
        if m.unit == "분수" and 0 < m.value < 1:
            m = replace(m, value=m.value * 100, raw=m.raw * 100, unit="pct")
        elif not m.unit and (noun := _NOUN.match(text, m.end)):
            name = _NOUN_END.sub("", noun[1])
            name = claims.stem(name)
            if not name or name in _NOT_NOUN:
                out.append(m)
                continue
            m = replace(m, unit=f"#{name}", shown=f"{m.shown}{name}", end=m.end + len(name))
        out.append(m)
    return out


FEW = 4  # 한 자리에 같은 단위의 수가 이보다 많으면 우연히 맞는 짝이 흔하다

Found = tuple[Measure, Measure, Measure]  # (셈한 수, 바탕의 두 수)


def found(text: str, allowed: Sequence[str]) -> list[Found]:
    """자료에 없는 수 가운데 자료의 수로 셈한 것. 바탕의 두 수는 한 문장, 한 조각, 문장이 든 조각
    모두의 차례로 찾는다. 문장이 바탕의 수를 하나도 말하지 않았으면 수가 몇 없는 자리에서만 믿고,
    조각이 다르면 믿지 않는다."""
    here = _read(text)
    parts = [number_conflicts.SENTENCE_GAP.split(t) for t in allowed]
    sentences = [s for part in parts for s in part if s]
    shares = _shares(text, sentences)
    times = _same_often(text, sentences)
    taken = [(m.start, m.end) for m, _, _ in (*shares, *times)]
    rows = [[_read(s) for s in part] for part in parts]
    whole = [[m for row in part for m in row] for part in rows]
    near = [_distinct(r) for r in (*(row for part in rows for row in part), *whole)]
    every = [m for part in whole for m in part]
    across = _distinct(every)
    known = {(m.value, m.unit): m for m in every}
    said = {(m.value, m.unit) for m in here}
    out: list[Found] = [*shares, *times]
    seen: dict[tuple, tuple[Measure, Measure] | None] = {}
    for m in here:
        if (same := known.get((m.value, m.unit))) is not None:
            if m.unit == "pct" and ("분" in m.shown) != ("분" in same.shown):  # 25% ↔ 4분의 1
                out.append((m, same, same))
            continue
        if not _usable(m):
            continue
        if any(a <= m.start < b for a, b in taken):
            continue
        key = (m.raw, m.value, m.unit, m.per)
        if key not in seen:  # 같은 수를 여러 번 적은 글
            two = source_of(m, near, said, pairs_only=len(near) - len(whole)) or source_of(
                m, [across], said, few=0
            )
            products = (p for t in allowed if (p := _product(m, t) or _per_other(m, t)))
            seen[key] = two or next(products, None)
        two = seen[key]
        if two is not None:
            out.append((m, *two))
    return out


def _same_often(text: str, sentences: Sequence[str]) -> list[Found]:
    """달리 적은 같은 잦기 — "분기마다 한 번" 을 "1년에 네 번" 으로."""
    there = [o for s in sentences for o in often(s)]
    out = []
    for rate, m in often(text):
        if (same := next((k for r, k in there if r == rate), None)) is not None:
            out.append((m, same, same))
    return out


def as_written(m: Measure, texts: Sequence[str]) -> str:
    """셈할 때 고쳐 적은 수("130초")를 글에 적힌 그대로("2분 10초")."""
    want = claims.squash(m.shown)
    for t in texts:
        for k in (*(k for _, k in often(t)), *_read(t)):
            if k.value == m.value and k.unit == m.unit:
                return k.shown
            if claims.squash(number_words.plain(k.shown)) == want:
                return k.shown
    return m.shown


def without(text: str, computed: Sequence[Found]) -> str:
    """셈한 수를 뺀 글 — 나머지를 여느 때처럼 검사한다."""
    for m, _, _ in sorted(computed, key=lambda f: -f[0].start):
        text = f"{text[: m.start]} {text[m.end :]}"
    return text


def source_of(
    m: Measure,
    places: Sequence[Sequence[Measure]],
    said: Collection[tuple[Fraction, str]],
    few: int = FEW,
    pairs_only: int = 0,
) -> tuple[Measure, Measure] | None:
    """m 을 셈할 수 있는 두 수. pairs_only: 이 차례의 자리부터는 전체 × 비율을 믿지 않는다 — 한
    문장에 있어야 그 비율이 그 전체의 것이다."""
    for n, place in enumerate(places):
        rows = _distinct(place)
        told = [i for i, k in enumerate(rows) if (k.value, k.unit) in said]
        units = Counter(k.unit for k in rows)
        trusted = {
            u: sum(c for v, c in units.items() if edit_measures.same_unit(v, u)) <= few
            for u in units
        }
        for i, a in enumerate(rows):
            # 수가 많은 표에서는 문장이 말한 수가 든 짝만 믿으므로 그것만 본다
            every = trusted[a.unit] or i in told
            for b in rows[i + 1 :] if every else (rows[k] for k in told if k > i):
                if n >= pairs_only and (a.unit == "pct") != (b.unit == "pct"):
                    continue
                if explains(m, a, b):
                    return a, b
    return None


def _distinct(place: Sequence[Measure]) -> list[Measure]:
    return list({(k.value, k.unit, k.per): k for k in place if _usable(k)}.values())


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
