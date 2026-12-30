"""고친 글의 수·단위·조건 (ADR 0134) — 순수 함수.

수는 늘 **(값, 단위, 주기)** 로 견준다. "10MΩ" 과 "10kΩ", "월 1회" 와 "주 1회", "15%" 와 "15%p" 는
다른 것이고, "5,000만 원" 과 "5천만 원", "1.5km" 와 "1500m", "한 달에 한 번" 과 "월 1회" 는 같은
것이다. 조건(이상·이하·초과·미만·이내)은 그것이 붙은 수나 말(기준치)을 찾아 짝을 짓고, 짝의 방향이
다르면 뒤집힌 것이다.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from rra.domain.rules import edit_words
from rra.domain.rules import invented_claims as claims

# ── 1. 단위 ───────────────────────────────────────────────
_NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
_LATIN_UNITS: dict[str, tuple[str, Fraction]] = {}


def _family(dim: str, **units: str) -> None:
    for name, factor in units.items():
        _LATIN_UNITS[name] = (dim, Fraction(factor))


_family("length", mm="1/1000", cm="1/100", m="1", km="1000", nm="1/1000000000")
_family("area", mm2="1/1000000", cm2="1/10000", m2="1", km2="1000000", ha="10000")
_family("volume", cm3="1/1000000", m3="1", L="1/1000", l="1/1000", mL="1/1000000", ml="1/1000000")
_family("mass", μg="1/1000000000", mg="1/1000000", g="1/1000", kg="1", t="1000")
_family("time", ms="1/1000", s="1", sec="1", min="60", h="3600", hr="3600")
_family("volt", mV="1/1000", V="1", kV="1000")
_family("ampere", mA="1/1000", A="1", kA="1000")
_family("ohm", mΩ="1/1000", Ω="1", kΩ="1000", MΩ="1000000", GΩ="1000000000")
_family("watt", W="1", kW="1000", MW="1000000", GW="1000000000")
_family("energy", Wh="1", kWh="1000", MWh="1000000", GWh="1000000000")
_family("hertz", Hz="1", kHz="1000", MHz="1000000", GHz="1000000000")
_family("pascal", Pa="1", hPa="100", kPa="1000", MPa="1000000", bar="100000")
_family("newton", N="1", kN="1000")
_family("byte", KB="1", MB="1000", GB="1000000", TB="1000000000")
for _name in ("dB", "lx", "rpm", "ppm", "ppb", "°", "°C", "°F", "K", "J", "kJ", "cal", "fps", "lm"):
    _LATIN_UNITS[_name] = (_name, Fraction(1))
_LATIN_UNITS |= {
    "%": ("pct", Fraction(1)),
    "‰": ("pct", Fraction(1, 10)),
    "%p": ("pp", Fraction(1)),
    "%P": ("pp", Fraction(1)),
}
_ALIASES = {"KM": "km", "Km": "km", "KG": "kg", "Kg": "kg", "db": "dB", "DB": "dB",
            "KV": "kV", "Kv": "kV", "M": "m", "HZ": "Hz", "hz": "Hz", "KW": "kW", "°c": "°C",
            "RPM": "rpm"}  # fmt: skip

# 한글 단위 — (갈래, 배수). 뒤에 오면 단위가 아닌 글자를 함께 적는다("2차 량" 이 아니라 "차량").
_DAY = 86400
_KO: tuple[tuple[str, str, int | str, str], ...] = (
    ("퍼센트포인트", "pp", 1, ""),
    ("%포인트", "pp", 1, ""),
    ("퍼센트", "pct", 1, ""),
    ("프로", "pct", 1, "그|젝|세|토"),
    ("밀리미터", "length", "1/1000", ""),
    ("센티미터", "length", "1/100", ""),
    ("킬로미터", "length", 1000, ""),
    ("미터", "length", 1, ""),
    ("킬로그램", "mass", 1, ""),
    ("그램", "mass", "1/1000", ""),
    ("톤", "mass", 1000, ""),
    ("킬로볼트", "volt", 1000, ""),
    ("볼트", "volt", 1, ""),
    ("데시벨", "dB", 1, ""),
    ("제곱미터", "area", 1, ""),
    ("세제곱미터", "volume", 1, ""),
    ("차년도", "ord", 1, ""),
    ("년차", "ord", 1, ""),
    ("년도", "month", 12, ""),
    ("개년", "month", 12, ""),
    ("년간", "month", 12, ""),
    ("년", "month", 12, ""),
    ("개월", "month", 1, ""),
    ("달러", "달러", 1, ""),
    ("달", "month", 1, "성"),
    ("유로", "유로", 1, ""),
    ("주일", "time", 7 * _DAY, ""),
    ("주간", "time", 7 * _DAY, ""),
    ("주기", "주기", 1, ""),
    ("주", "time", 7 * _DAY, "요|변|행|의|민|차|된"),
    ("일간", "time", _DAY, ""),
    ("일", "time", _DAY, "반|부|정|시|괄|관|본|상|률|치|체"),
    ("시간", "time", 3600, ""),
    ("분기", "분기", 1, ""),
    ("분", "time", 60, "야|의|류|석|포|할|산|과|리|량|배"),
    ("초", "time", 1, "기|과|안|래"),
    ("시", "시", 1, "설|행|험|스|작|점|범|민|기|공|정|도"),
    ("월", "월", 1, "간"),
    ("개소", "곳", 1, ""),
    ("개", "개", 1, "발|선|통|량|편|념|방|정|시|입|최"),
    ("곳", "곳", 1, ""),
    ("회차", "ord", 1, ""),
    ("회", "회", 1, "의|사|전|복|선"),
    ("번째", "ord", 1, ""),
    ("번", "회", 1, "호"),
    ("차례", "회", 1, ""),
    ("차", "ord", 1, "량|선|로|종|단|이|트|체|륜"),
    ("건", "건", 1, "물|설|강|축|전|널"),
    ("명", "명", 1, "령|칭|확|시"),
    ("사람", "명", 1, ""),
    ("인", "명", 1, "력|원|건|증|식|터|공|근|프"),
    ("대", "대", 1, "비|상|형|책|부|중|응|기|안"),
    ("량", "량", 1, ""),
    ("편성", "편성", 1, ""),
    ("종류", "종", 1, ""),
    ("가지", "종", 1, ""),
    ("종", "종", 1, "료|합|점|이|단|사"),
    ("단계", "단계", 1, ""),
    ("호선", "호선", 1, ""),
    ("등급", "등급", 1, ""),
    ("배", "배", 1, "수|출|치|선|관|터|차|포|달|정|분|전"),
    ("조", "조", 1, "사|건|정|치|직|명|성|합"),
    ("팀", "팀", 1, ""),
    ("층", "층", 1, ""),
    ("칸", "칸", 1, ""),
    ("쪽", "쪽", 1, ""),
    ("점", "점", 1, "검|차|진|유"),
    ("세", "세", 1, "부|트|척|대"),
    ("원", "원", 1, "인|칙|격|자|본|활|료|형|문|리"),
    ("도", "도", 1, "입|로|구|달|면|시|착|출|표|움|록"),
)
_KO_UNITS = {name: (dim, Fraction(factor)) for name, dim, factor, _ in _KO}
_KO_UNIT = "|".join(
    f"{name}(?!{stop})" if stop else name
    for name, _, _, stop in sorted(_KO, key=lambda u: -len(u[0]))
)
_KO_AT = re.compile(rf"\s?({_KO_UNIT})")
# 띄어 쓴 로마자는 아는 단위일 때만 단위다 ("3 AI 모델")
_SIGN_UNIT = r"[A-Za-z%‰°µμΩ\u2126\u2103\u2109\u3371-\u33DF²³]+[23]?(?![\d])"
_LATIN_AT = re.compile(rf"(\s?)({_SIGN_UNIT}(?:/{_SIGN_UNIT})?)")
# 같은 것을 세는 말끼리 — "다섯 곳" 을 "다섯 개 역" 으로 써도 같은 수다
_SAME = ({"곳", "개"}, {"건", "개"}, {"도", "°C"}, {"도", "°"}, {"종", "개"})
_NO_PERIOD = frozenset(
    "월 year ord 시 단계 호선 등급 분기 주기 층 분수".split()
)  # 주기가 붙지 않는 수


def _latin(raw: str) -> tuple[str, Fraction]:
    text = unicodedata.normalize("NFKC", raw).replace("\u00b5", "μ").replace("Ω", "Ω")
    text = text.replace("∕", "/")
    top, _, bottom = text.partition("/")
    a = _LATIN_UNITS.get(_ALIASES.get(top, top))
    if not bottom:
        return a or (text, Fraction(1))
    b = _LATIN_UNITS.get(_ALIASES.get(bottom, bottom))
    if a is None or b is None:
        return text, Fraction(1)
    return f"{a[0]}/{b[0]}", a[1] / b[1]


# ── 2. 수 읽기 ─────────────────────────────────────────────
_SMALL = {"십": 10, "백": 100, "천": 1000}
_BIG = {"만": 10**4, "억": 10**8, "조": 10**12}
_TERM = re.compile(
    rf"({_NUM})(?:\s*([십백천])(?=\s*[만억원명건개대회]|\s*조\s*원|[\s,.]|$))?"
    rf"(?:\s*(만|억|조(?=\s*(?:원|달러)|\s*\d[\d,]*\s*[십백천]?\s*억)))?"
)
_NATIVE = dict(zip("한 두 세 네 다섯 여섯 일곱 여덟 아홉 열".split(), range(1, 11), strict=True))
_NATIVE_AT = re.compile(
    rf"(?<![가-힣])({'|'.join(_NATIVE)})\s*(배|건|회|개소|개월|개|명|사람|대|곳|가지|번"
    rf"|차례|달|주|시간)"
    r"(?!로)"
)
IDIOM = re.compile(
    r"한\s*번에|한\s*번\s*더|다시\s*한\s*번|한\s*번(?=\s+[가-힣]+면\s)|(?<![가-힣])한번(?=\s)"
)  # 수를 센 말이 아니다
_DAYS = {"이틀": 2, "사흘": 3, "나흘": 4, "닷새": 5, "엿새": 6, "이레": 7, "열흘": 10, "보름": 15}
_DAYS_AT = re.compile(rf"(?<![가-힣])({'|'.join(_DAYS)})")
_FRACTION = re.compile(r"(?<![\d/.])(\d{1,3})/(\d{1,3})(?![\d/])|(\d{1,3})\s*분의\s*(\d{1,3})")
_HALF = re.compile(r"절반")

_PERIOD = {
    "day": r"매일|하루|일일|1\s*일|일",
    "week": r"매주|일주일|주",
    "month": r"매월|매달|월|한\s*달|1\s*개?월",
    "quarter": r"매\s*분기|분기",
    "half": r"매\s*반기|반기",
    "year": r"매년|해마다|연간|연|1\s*년|년간",
    "hour": r"매\s*시간|시간(?=당)|1\s*시간(?=에|당)",
}
_PERIOD_AT = re.compile(
    r"(?:(?<![가-힣\d])|(?<![가-힣\d]\s)(?<=\s))(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in _PERIOD.items())
    + r")(?:\s*(?:에|당|마다|별로?|평균|간))?\s*(?:약|평균|총|각각|최대|최소|최소한)?\s*$"
)
_PER_AFTER = re.compile(r"\s*/\s*(일|주|월|년|분기|시간)")
_AFTER_CLASS = {"일": "day", "주": "week", "월": "month", "년": "year", "분기": "quarter",
                "시간": "hour"}  # fmt: skip
_CYCLES = {
    "day": re.compile(r"매일|하루|일일|(?<![가-힣\d])일\s*\d"),
    "week": re.compile(r"매주|주마다|일주일|(?<![가-힣\d])주\s*\d"),
    "month": re.compile(r"매월|매달|달마다|한\s*달|월별|(?<![가-힣\d])월\s*\d"),
    "quarter": re.compile(r"분기(?!점)"),
    "half": re.compile(r"반기"),
    "year": re.compile(r"매년|해마다|연간|연도별|1년에|한\s*해|(?<![가-힣\d])연\s*\d"),
    "hour": re.compile(r"매\s*시간|시간당|1\s*시간에"),
}
_EVERY = {
    "day": re.compile(r"매일"),
    "week": re.compile(r"매주|주마다"),
    "month": re.compile(r"매월|매달|달마다"),
    "quarter": re.compile(r"매\s*분기|분기마다|분기별"),
    "half": re.compile(r"매\s*반기|반기마다|반기별"),
    "year": re.compile(r"매년|해마다"),
}


# "6개월마다" 를 "6개월에 한 번씩" 으로 쓴 것 — 허용 글이 되풀이를 말할 때만 새 수가 아니다
_ONCE = re.compile(r"(?<=에)\s*(?:한\s*번|1회)씩?|(?<=마다)\s*(?:한\s*번|1회)씩?")
_AGAIN = re.compile(r"마다|별로|매(?:일|주|월|달|년|\s*분기)")
# "열에 하나"·"셋 중 하나"
_ONE_IN = re.compile(
    r"(?<![가-힣])(?:둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열|스물|백)\s*(?:에|중에?|가운데)\s*"
    r"(?:하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉)"
)


@dataclass(frozen=True)
class Measure:
    value: Fraction
    unit: str  # 갈래. 모르면 빈 글
    per: str  # 주기. 없으면 빈 글
    raw: Fraction  # 단위를 곱하지 않은 수
    shown: str
    start: int
    end: int
    native: bool = False


_NEAR = 24  # 앞말(주기·부호)은 이만큼만 거슬러 본다 — 글 전체를 다시 훑으면 수가 많을 때 느리다


def _sign(text: str, at: int) -> tuple[str, int]:
    low = max(0, at - _NEAR)
    before = text[low:at]
    if before.endswith("±"):
        return "±", at - 1
    if m := re.search(r"영하\s*$", before):
        return "-", low + m.start()
    if re.search(r"(?:^|(?<=[\s(~]))[-−–]$", before):
        return "-", at - 1
    return "", at


def _number(text: str, m: re.Match[str]) -> tuple[Fraction, int]:
    """ "1억 2천만" 처럼 이어진 자리까지 읽은 값과 끝 자리."""
    total, end, floor = Fraction(0), m.start(), None
    at: re.Match[str] | None = m
    while at is not None:
        size = _SMALL.get(at[2] or "", 1) * _BIG.get(at[3] or "", 1)
        if floor is not None and (size >= floor or (size == 1 and not _money(text, at.end()))):
            break
        total += Fraction(at[1].replace(",", "")) * size
        end = at.end()
        if not at[3]:
            break
        floor = _BIG[at[3]]
        gap = _GAP.match(text, end)
        at = _TERM.match(text, gap.end() if gap else end)
    return total, end


_GAP = re.compile(r"\s*")
_WON = re.compile(r"\s*원")


def _money(text: str, at: int) -> bool:
    return _WON.match(text, at) is not None


def _blank(text: str, pattern: re.Pattern[str]) -> str:
    return pattern.sub(lambda m: " " * len(m[0]), text)


@lru_cache(maxsize=256)
def measures(text: str) -> tuple[Measure, ...]:
    """글에 적힌 수. 문장마다 같은 원문을 다시 읽지 않게 기억해 둔다."""
    text = _blank(text, IDIOM)
    out: list[Measure] = []
    for m in _FRACTION.finditer(text):
        top, bottom = (m[1], m[2]) if m[1] else (m[4], m[3])
        if int(bottom):
            v = Fraction(int(top), int(bottom))
            out.append(Measure(v, "분수", "", v, m[0], m.start(), m.end()))
    for m in _HALF.finditer(text):
        out.append(Measure(Fraction(50), "pct", "", Fraction(50), m[0], m.start(), m.end(), True))
    for m in _DAYS_AT.finditer(text):
        n = Fraction(_DAYS[m[1]])
        out.append(Measure(n * _DAY, "time", "", n, m[0], m.start(), m.end()))
    taken = {i for x in out for i in range(x.start, x.end)}
    for m in _NATIVE_AT.finditer(text):
        dim, factor = _KO_UNITS[m[2]]
        n = Fraction(_NATIVE[m[1]])
        per, start = _per(text, m.start(), m.end())
        out.append(Measure(n * factor, dim, per, n, text[start : m.end()], start, m.end(), True))
    at = 0
    while m := _TERM.search(text, at):
        at = m.end()
        before = text[m.start() - 1] if m.start() else ""
        if re.match(r"[A-Za-z0-9_#./]", before) or re.search(
            r"[A-Za-z]-$", text[max(0, m.start() - 2) : m.start()]
        ):
            continue
        if m.start() in taken:
            continue
        n, end = _number(text, m)
        dim, factor, end = _unit_at(text, end)
        if dim == "month" and factor == 12 and 1900 <= n <= 2100:
            dim, factor = "year", Fraction(1)
        sign, start = _sign(text, m.start())
        per, start = ("", start) if dim in _NO_PERIOD else _per(text, start, end)
        if after := _PER_AFTER.match(text, end):
            if dim not in _NO_PERIOD:
                per, end = _AFTER_CLASS[after[1]], after.end()
        value = n * factor
        if sign == "-":
            n, value = -n, -value
        elif sign:
            dim = f"±{dim}"
        out.append(Measure(value, dim, per, n, text[start:end].strip(), start, end))
        at = max(at, end)
    # "1년에 2회" 의 "1년" 은 주기다
    inside = {i: y.end for y in out if y.per for i in range(y.start, y.end)}
    out = [x for x in out if x.end >= inside.get(x.start, 0)]
    return tuple(sorted(out, key=lambda x: x.start))


def _per(text: str, start: int, end: int) -> tuple[str, int]:
    low = max(0, start - _NEAR)
    if m := _PERIOD_AT.search(text[low:start]):
        return str(m.lastgroup), low + m.start()
    return "", start


def _unit_at(text: str, at: int) -> tuple[str, Fraction, int]:
    if m := _KO_AT.match(text, at):
        dim, factor = _KO_UNITS[m[1]]
        return dim, factor, m.end()
    if m := _LATIN_AT.match(text, at):
        dim, factor = _latin(m[2])
        known = _ALIASES.get(m[2], m[2]) in _LATIN_UNITS or "/" in dim or dim != m[2]
        if not m[1] or known:
            return dim, factor, m.end()
    return "", Fraction(1), at


def same_unit(a: str, b: str) -> bool:
    return a == b or {a, b} in _SAME


class Known:
    """허용 글의 수 — 값으로 찾는다. 단위·주기까지 같은 것은 하나만 둔다."""

    def __init__(self, found: Iterable[Measure]) -> None:
        self.at: dict[Fraction, list[Measure]] = {}
        for k in {(k.value, k.unit, k.per, k.raw): k for k in found}.values():
            for n in {k.value, k.raw}:
                self.at.setdefault(n, []).append(k)

    def near(self, m: Measure) -> list[Measure]:
        return [k for n in {m.value, m.raw} for k in self.at.get(n, ())]


@lru_cache(maxsize=64)
def _pool(texts: tuple[str, ...]) -> Known:
    return Known(k for t in texts for k in measures(t or ""))


def _match(m: Measure, known: Known) -> list[Measure]:
    """값과 단위가 같은 것. 한쪽에 단위가 없으면 수만 견준다."""
    return [
        k
        for k in known.near(m)
        if (k.value == m.value and same_unit(k.unit, m.unit))
        or (k.raw == m.raw and (not k.unit or not m.unit))
    ]


def all_known(found: Sequence[Measure], pool: Sequence[str]) -> bool:
    known = _pool(tuple(pool))
    return all(_match(m, known) for m in found)


def wrong(text: str, pool: Sequence[str]) -> list[tuple[str, str]]:
    """허용 글에 없는 수 — [(까닭, 표기)]. number(없는 수)·unit(단위·주기·부호)."""
    known = _pool(tuple(pool))
    sizes = {abs(n) for n in known.at}
    everywhere = " ".join(pool)
    tight = claims.squash(everywhere)
    out: list[tuple[str, str]] = [
        ("number", m[0]) for m in _ONE_IN.finditer(text) if claims.squash(m[0]) not in tight
    ]
    text = without_once(text, everywhere)
    if _AT_ONCE.search(everywhere):  # "한 번에 200kg" → "1회 200kg"
        text = _blank(text, _EACH)
    for m in measures(text):
        same = _match(m, known)
        if not same:
            if m.shown.endswith("사람") and m.raw > 1:
                out.append(("number", m.shown))
            if m.native:
                continue  # 한글 수는 `invented_claims` 가 본다
            seen = bool({abs(m.raw), abs(m.value)} & sizes)
            out.append(("unit" if seen else "number", m.shown))
        elif m.per and all(k.per != m.per for k in same):
            if any(k.per for k in same) or not _CYCLES[m.per].search(everywhere):
                out.append(("unit", m.shown))
    given = {k for k, p in _CYCLES.items() if p.search(everywhere)}
    for name, pattern in _EVERY.items():
        if given and name not in given and (hit := pattern.search(text)):
            out.append(("unit", hit[0]))
    return list(dict.fromkeys(out))


def same_cycle(word: str, pool: Sequence[str]) -> bool:
    """ "매월" 처럼 주기를 말하는 낱말이고, 그 주기가 허용 글에 다른 꼴("월 1회")로 있는가."""
    text = " ".join(pool)
    return any(p.match(word) and _CYCLES[k].search(text) for k, p in _EVERY.items())


_AT_ONCE = re.compile(r"한\s*번에")
_EACH = re.compile(r"(?<![\d.가-힣])1회(?:당|에)?(?=\s*(?:최대\s*)?\d)")


_UPTO = re.compile(r"[가-힣]{0,2}?\s*까지")


def up_to_known(text: str, pool: Sequence[str]) -> str:
    """ "최대 200kg" 의 "최대" 를 뺀 글 — 허용 글의 "200kg까지" 와 같은 말일 때만."""
    if "최대" not in text:
        return text
    limits = Known(m for t in pool for m in measures(t or "") if _UPTO.match(t, m.end))

    def keep(hit: re.Match[str]) -> str:
        after = measures(text[hit.end() : hit.end() + 40])[:1]
        return "" if after and after[0].start == 0 and _match(after[0], limits) else hit[0]

    return re.sub(r"최대\s*(?=\d)", keep, text)


def without_once(text: str, pool: str) -> str:
    return _blank(text, _ONCE) if _AGAIN.search(pool) else text


def without_known(text: str, pool: Sequence[str]) -> str:
    """허용 글에 있는 수를 지운 글 — 남은 수 표기는 `invented_claims` 가 본다."""
    known = _pool(tuple(pool))
    text = without_once(text, " ".join(pool))
    if _AT_ONCE.search(" ".join(pool)):
        text = _blank(text, _EACH)
    out = list(text)
    for m in measures(text):
        if _match(m, known):
            out[m.start : m.end] = " " * (m.end - m.start)
    return "".join(out)


def lost(before: str, after: str) -> list[str]:
    kept = Known(measures(after))
    cycles = {k for k, p in _CYCLES.items() if p.search(after)}
    cycles |= {m.per for m in measures(after) if m.per}
    out = []
    for m in measures(before):
        if m.native and m.raw == 1 and not m.per:
            continue  # "상담사 한 명이" 의 "한 명" 은 줄여도 뜻이 같다
        same = _match(m, kept)
        # "매일 18km를 걷는다" → "매일 걷는 거리는 18km" — 주기를 떼어 적은 것은 없어진 것이 아니다
        if not same or (m.per and m.per not in cycles and not any(k.per for k in same)):
            out.append(m.shown)
    hay = claims.squash(plain(after))
    rough = [n for n in claims.korean_numbers(plain(before)) if not measures(n)]
    out += [n for n in rough if claims.squash(n) not in hay]
    return list(dict.fromkeys(out))


def reordered(before: str, after: str) -> bool:
    a = [(m.value, m.unit) for m in measures(before)]
    b = [(m.value, m.unit) for m in measures(after)]
    in_a, in_b = Counter(a), Counter(b)
    both = {c for c in a if in_a[c] == 1 and in_b[c] == 1}
    if [c for c in a if c in both] == [c for c in b if c in both]:
        return False
    old, new = _beside(before), _beside(after)  # 차례만 바뀌고 대상이 그대로면 알리지 않는다
    where: dict[str, list[tuple]] = {}
    for o in both:
        for w in old[o]:
            where.setdefault(w, []).append(o)
    for c in both:
        score = Counter(o for w in new[c] for o in where.get(w, ()))
        if not score[c] or any(n >= score[c] for o, n in score.items() if o != c):
            return True
    return False


_NOT_OWNER = re.compile(r"\d|이(?:다|며|고)|임(?![가-힣])|입니다")


_BESIDE = 200  # 한 절로 보는 길이


def _beside(text: str) -> dict[tuple, set[str]]:
    """수마다 같은 절에 있는 말."""
    out: dict[tuple, set[str]] = {}
    for m in measures(text):
        low, high = max(0, m.start - _BESIDE), min(len(text), m.end + _BESIDE)
        start = max(low - 1, *(text.rfind(c, low, m.start) for c in (". ", ", ", "\n")))
        ends = [e for c in (". ", ", ", "\n") if (e := text.find(c, m.end, high)) >= 0]
        clause = text[start + 1 : m.start] + " " + text[m.end : min(ends, default=high)]
        out[(m.value, m.unit)] = {w for w in clause.split() if not _NOT_OWNER.match(w)}
    return out


_UNIT_GAP = re.compile(r"(?<=\d)\s+(?=(?:[a-zA-Z]{1,4}(?![A-Za-z])|%))")
_COMMA = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def plain(text: str) -> str:
    """수의 표기만 맞춘 글 — "1,200종"·"65 dB"·"5천만 원" 을 "1200종"·"65dB"·"50000000원" 으로.
    다른 검사(`invented_claims`)에 넘길 때 쓴다."""
    out, last, at = [], 0, 0
    while m := _TERM.search(text, at):
        at = m.end()
        if not (m[2] or m[3]):
            continue
        value, end = _number(text, m)
        if value.denominator == 1:
            out += [text[last : m.start()], str(value)]
            last = end + (1 if text[end : end + 2] in (" 원", " 명") else 0)
        at = max(at, end)
    return _UNIT_GAP.sub("", _COMMA.sub("", "".join([*out, text[last:]])))


_NAMES = {v: k for k, v in _NATIVE.items()}
_FORMS = {"곳": ("곳", "개소", "개"), "개": ("개", "곳", "개소", "건"), "회": ("회", "번", "차례"),
          "건": ("건", "개"), "명": ("명",), "대": ("대",), "종": ("가지", "종류"),
          "배": ("배",)}  # fmt: skip


def number_forms(text: str) -> str:
    """같은 수의 다른 표기 — "두 곳" 이 있으면 "2곳"·"두 개", "3대" 가 있으면 "세 대"."""
    out: list[str] = []
    for m in measures(text):
        if m.unit == "pct" and m.value == 50:
            out += ["절반", "50%"]
        if m.raw.denominator != 1 or not 0 < m.raw <= 99:
            continue
        n = int(m.raw)
        for u in _FORMS.get(m.unit, ()):
            out.append(f"{n}{u}")
            if n in _NAMES:
                out.append(f"{_NAMES[n]} {u}")
    return " ".join(out)


# ── 3. 조건 (이상·이하·초과·미만·이내) ─────────────────────────
_COMPARE = re.compile(
    r"(?P<ge>이상(?![하한]))|(?P<le>이하(?![고여며는다기])|이내(?![고며])"
    r"|(?<=[초분일월년간])\s*안(?=에\s))|(?P<gt>초과(?!\s*(?:근무|수당))|상회|웃[도돌]"
    r"|넘(?=[는어으은을게지기었겨긴길])"
    r"(?!어(?:지|가|오|뜨|져|갔|왔|간|온)))|(?P<lt>미만|하회|밑[도돌]|못\s*미[치쳐]|미치지\s*못)"
    rf"|(?P<ge2>(?:최소한?|적어도)(?!화)(?=\s*(?:약\s*)?{_NUM}))"
    rf"|(?P<le2>(?:최대한?|많아야|길어야)(?!화)(?=\s*(?:약\s*)?{_NUM}))"
    r"|(?P<after>이후)|(?P<before>이전)"
)
_TURN = {"ge": "lt", "lt": "ge", "gt": "le", "le": "gt"}
_NOT_NEXT = re.compile(r"\A(?:[이가]|하지|되지|[어]?지|돌지)?\s*(?:않|아니|아닌|못)")
_VERB_LIKE = re.compile(r"\A(?:상회|하회|웃|밑|넘|못|미치)")
# 앞말이 '기준' 인 꼴 — "이상" 은 "이상 징후" 의 뜻으로도 쓰여 앞말을 봐야 한다
_THRESHOLD = re.compile(
    r"(?:기준|한계|목표|허용|평균|상한|하한|수준|정원|절반|규정|요구|권장|예상|정격"
    r"|[가-힣](?:치|값|량|률|율|폭|선))"
    r"[을를이가은는의도]?\s*$"
)
_ELLIPSIS = re.compile(
    r"\A(?:이면|이거나|인\s|일\s|일\s*때|인\s*경우|시(?=[\s,:])|\s*시(?=[\s,:])|\s*[:：])"
)
_STOP = re.compile(r"[.!?;]\s|[.!?;]$|\n")


@dataclass(frozen=True)
class Bound:
    kind: str
    anchor: tuple | None  # 붙은 수 또는 말
    words: frozenset[str]  # 그 조건에 따르는 말 — 짝을 지을 때 쓴다
    shown: str


def _anchor(text: str, at: int) -> tuple[tuple | None, str]:
    low = max(0, at - 60)
    near = text[low:at]
    end = low + len(re.sub(r"[을를이가은는의에보다]*\s*$", "", near))
    for m in measures(text):
        if m.start < end <= m.end and m.end <= at:
            return ("n", m.value, m.unit), m.shown
        if m.start >= end:
            break
    if _THRESHOLD.search(near):
        word = claims.stem(near.split()[-1])
        return ("w", word), word
    return None, ""


@lru_cache(maxsize=256)
def bounds(text: str) -> tuple[Bound, ...]:
    found = []
    hits = list(_COMPARE.finditer(text))
    for i, m in enumerate(hits):
        kind = str(m.lastgroup)
        if kind.endswith("2"):
            kind = kind[:2]
            num = next((x for x in measures(text) if x.end > m.end()), None)
            anchor: tuple | None = ("n", num.value, num.unit) if num else None
            name = num.shown if num else ""
            shown = m[0] + " " + re.sub(rf"\A.*{m[0]}\s*", "", name)
        else:
            anchor, name = _anchor(text, m.start())
            if anchor is None and (kind in ("ge", "after", "before") or _VERB_LIKE.match(m[0])):
                if kind != "ge" or not _ELLIPSIS.match(text[m.end() : m.end() + 20]):
                    continue
            if kind in ("after", "before") and anchor is not None and anchor[0] != "n":
                continue
            shown = f"{name} {m[0]}".strip()
        if kind in _TURN and _NOT_NEXT.match(text[m.end() : m.end() + 20]):
            kind = _TURN[kind]
        stop = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        end = _STOP.search(text, m.end(), stop)
        tail = text[m.end() : end.start() if end else stop]
        found.append(Bound(kind, anchor, frozenset(edit_words.heads(tail)), shown))
    return tuple(found)


def flipped_bounds(sentence: str, source: str, rest: Sequence[str] = ()) -> list[str]:
    """원문과 방향이 다른 조건. 원문에 조건이 없으면 같은 칸의 글·근거에서 찾는다."""
    src = bounds(source) or [b for t in rest for b in bounds(t)]
    out: list[str] = []
    for b in bounds(sentence):
        same = [s for s in src if b.anchor is not None and s.anchor == b.anchor]
        if not same:
            if b.anchor is not None and b.anchor[0] == "n":
                continue  # 원문에서 조건이 없던 수 — 알린다(`bound_changes`)
            same = [s for s in src if s.anchor is None or s.anchor[0] == "w"]
        if not same:
            continue
        mine = [s for s in same if s.kind == b.kind]
        if not mine:
            out.append(b.shown)
        elif len(mine) < len(same):  # 같은 말에 두 조건 — 뒤따르는 말로 짝을 짓는다
            other = max(len(b.words & s.words) for s in same if s.kind != b.kind)
            if other > max(len(b.words & s.words) for s in mine):
                out.append(b.shown)
    return out


_ROUGHLY = r"(?:약|대략|얼추|거의)"
_ROUGH_BEFORE = re.compile(rf"(?<![가-힣]){_ROUGHLY}\s*({_NUM})")
_ROUGH_AFTER = re.compile(rf"({_NUM})\s*[가-힣A-Za-z%]{{0,3}}\s*(?:내외|안팎|가량|정도|쯤)")
_EXACT = re.compile(rf"(?:정확히|딱|꼭)\s*{_NUM}\S*")


_THAN = rf"(?<![\d.,])({_NUM}\s*[가-힣A-Za-z%℃㎜㎝㎞㎏㎡㎥/]{{0,5}}?)보다\s*(?:더\s*)?"
_MORE = re.compile(_THAN + r"(?=크|큰|클|많|길|긴|높|넓|무거|무겁|깊|빠르|빨)")
_LESS = re.compile(_THAN + r"(?=작|적|짧|낮|좁|가벼|가볍|얕|느리|느려)")


def _worded(text: str) -> str:
    """풀어 쓴 조건을 한 꼴로 — "2mm보다 크면" → "2mm 초과 크면". 조건이 바뀌었는지 볼 때만 쓴다."""
    return _LESS.sub(r"\1 미만 ", _MORE.sub(r"\1 초과 ", text))


def _still(shown: str, other: str) -> bool:
    """이하·최대가 없어도 그 수가 한도로 적혀 있는가 — "5톤까지"·"인양 한도: 5톤"."""
    n = re.search(_NUM, shown)
    if n is None or not re.search(r"까지|이하|이내|최대", shown):
        return False
    spot = re.search(rf"(?<![\d.,]){re.escape(n[0])}(?![\d]|[.,]\d)", other)
    if spot is None:
        return False
    return bool(
        re.search(r"한도|최대|능력|상한|용량", other[max(0, spot.start() - 14) : spot.start()])
        or re.match(r"\S{0,6}(?:까지|\s*이하|\s*이내)", other[spot.end() :])
    )


def bound_changes(before: str, after: str) -> list[str]:
    """새로 붙거나 사라진 조건, 어림말이 사라진 수."""

    def key(b: Bound) -> tuple:
        return (b.kind, b.anchor if b.anchor and b.anchor[0] == "n" else None)

    before, after = (
        _worded(before),
        _worded(after if "최대" in before else up_to_known(after, [before])),
    )
    a = [b for b in bounds(before) if b.kind in _TURN]
    b = [x for x in bounds(after) if x.kind in _TURN]
    have, made = {key(x) for x in a}, {key(x) for x in b}

    def other_side(x: Bound) -> bool:
        """ "2mm 이하이면 쓰고 2mm 초과면 바꾼다" 의 한쪽만 적었는가 — 남은 쪽이 같은 "
        "경계를 말한다."""
        turned = (_TURN[x.kind], key(x)[1])
        return turned[1] is not None and turned in have and turned in made

    out = [
        x.shown
        for x in a
        if key(x) not in made and not other_side(x) and not _still(x.shown, after)
    ]
    out += [x.shown for x in b if key(x) not in have and not _still(x.shown, before)]

    def rough(t: str) -> set[str]:
        return {n for p in (_ROUGH_BEFORE, _ROUGH_AFTER) for n in p.findall(t)}

    there = set(re.findall(_NUM, after))
    out += [f"약 {n}" for n in sorted(rough(before) - rough(after)) if n in there]
    out += [m[0] for m in _EXACT.finditer(after) if m[0] not in before]
    return list(dict.fromkeys(out))
