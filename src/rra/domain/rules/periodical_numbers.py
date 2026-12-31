"""자료의 수와 그 조건 (ADR 0147) — 뽑기, 견주기, 빠진 조건 찾기. 순수 함수.

자료의 글에서 남기는 것은 수와 단위, 그 수에 붙은 조건 말("최대·약·이상·예정")뿐이다. 쓸 때와 확정할
때 같은 `facts` 로 재므로, 쓸 때 지난 글이 확정할 때 걸리지 않는다.

글마다 다르게 적는 수는 한 꼴로 고쳐 읽는다(`_numbers`): "$1.5 billion" 은 "15억 달러",
"320 km/h" 는 "시속 320km", "two stations" 는 "2 stations", "⑤건" 은 "5건", "Ⅲ단계" 는 "3단계".
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache

from rra.domain.models.periodical import Fact, SourceDate
from rra.domain.models.periodical_diagram import Measure
from rra.domain.models.periodical_settings import ConditionSpec
from rra.domain.rules import edit_measures
from rra.domain.rules import invented_claims as claims
from rra.domain.rules import periodical_values as values

MAX_FACTS = 1000
_SPLIT = re.compile(r"([-±]?\d.*?[\d십백천만억조]?)\s*([^\d십백천만억조\s,.][^\d]*)?")
_NUM = r"\d[\d,]*(?:\.\d+)?"


# ── 한 꼴로 고쳐 읽기 ─────────────────────────────────────
_BIG = re.compile(
    rf"(?:US|A|HK)?([$€£¥])\s?({_NUM})\s?(thousand|million|billion|trillion|bn|tn|m|k)?(?![A-Za-z])"
    rf"|(?<![\w.,])({_NUM})\s?(thousand|million|billion|trillion|bn)\b"
    r"(?:\s(dollars|euros|pounds|won|yen)\b)?",
    re.IGNORECASE,
)
_SIZE = {"": 1, "k": 10**3, "thousand": 10**3, "m": 10**6, "million": 10**6, "bn": 10**9,
         "billion": 10**9, "tn": 10**12, "trillion": 10**12}  # fmt: skip
_MONEY = {"$": "달러", "€": "유로", "£": "파운드", "¥": "엔", "dollars": "달러", "euros": "유로",
          "pounds": "파운드", "won": "원", "yen": "엔"}  # fmt: skip
# 뒤에 붙은 돈의 기호 — "7.25 M€"·"3.2 €/km". "$" 는 수식의 끝("$x = 5$")과 헷갈려 읽지 않는다
_MONEY_AFTER = re.compile(
    rf"(?<![\w.,$€£¥])({_NUM})\s?(?:(k|M|bn)\s?)?([€£])(?!\s?\d)(?=$|[^A-Za-z가-힣])"
)
# "%/MWh"·"유로/km" 의 나누는 단위와, 글에서 앞에 적는 "MWh당"
_RATE = re.compile(r"(?<=[%로드])/([A-Za-z][A-Za-z\d²³]*)")
_RATE_BEFORE = re.compile(r"(?<![A-Za-z\d])([A-Za-z][A-Za-z²³]*)\s?당\s*(?:약|평균|최대|최소)?\s*$")
# 초록의 수식에서 한 자씩 띄어진 수 — "$\text{1 4 0}$ km/h"
_SPACED = re.compile(
    r"\\(?:text|mathrm|mathbf|rm)\s?\{\s*(\d(?:\s\d)*(?:\s?\.\s?\d(?:\s\d)*)?)\s*\}"
    r"|(?<=\$)(\d(?:\s\d)+(?:\s?\.\s?\d(?:\s\d)*)?)(?=\$)"
)
_ALONE = re.compile(r"\$(\d+(?:\.\d+)?)\$")
_SPEED = re.compile(rf"({_NUM})\s?(?:km/h|㎞/h|kph|kmph|km/hr|km per hour)(?![A-Za-z])", re.I)

_COUNTED = r"(?=[\s-](?!of\b|or\b|and\b|to\b|in\b|by\b|more\b|other\b)[a-z]{3,})"
_WORDS = dict(
    zip(
        "one two three four five six seven eight nine ten eleven twelve".split(),
        range(1, 13),
        strict=True,
    )
)
_NATIVE = {"열한": 11, "열두": 12, "열세": 13, "열네": 14, "열다섯": 15, "스무": 20}
# "five of the nine" 은 5 와 9, "a dozen" 은 12
_OUT_OF = re.compile(
    rf"\b({'|'.join(_WORDS)})\s(?:out\s)?of\s(?:the\s|its\s|their\s)?({'|'.join(_WORDS)})\b",
    re.IGNORECASE,
)
_DOZEN = re.compile(r"\b(half\s)?(?:(two|three|four)|an?)\s(dozen)\b", re.IGNORECASE)
_WORD_AT = re.compile(rf"\b({'|'.join(_WORDS)})\b{_COUNTED}", re.IGNORECASE)
_NATIVE_AT = re.compile(
    rf"(?<![가-힣])({'|'.join(_NATIVE)})(?=\s?(?:배|건|회|개|명|사람|대|곳|가지|번|차례|달|주|시간))"
)
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9,
          "X": 10}  # fmt: skip
_ROMAN_AT = re.compile(
    rf"(?<![A-Za-z0-9])({'|'.join(sorted(_ROMAN, key=len, reverse=True))})"
    r"(?=\s?(?:단계|차|기(?![가-힣])|호|급|등급|유형))"
)
_PHASE = re.compile(r"\b(?:phase|stage)\s(\d+|I{1,3}|IV|VI{0,3}|IX|X)\b", re.IGNORECASE)
_EN_UNITS = {
    "분": "minutes?|mins?", "시간": "hours?|hrs?", "초": "seconds?|secs?", "일": "days?",
    "주": "weeks?", "개월": "months?", "년": "years?", "%": r"per\s?cent",
    "%포인트": "percentage points?",
    "km": "kilomet(?:er|re)s?", "m": "met(?:er|re)s?", "mm": "millimet(?:er|re)s?",
    "cm": "centimet(?:er|re)s?", "톤": "tons?|tonnes?", "kg": "kilograms?",
    "명": "people|persons?|passengers?|workers?|employees|engineers",
    "곳": "stations?|sites?|locations?", "번째": "(?<=\\d)(?:st|nd|rd|th)",
}  # fmt: skip
_EN_AT = [
    (ko, re.compile(rf"(?<=\d)[\s-]?(?:{en})(?![A-Za-z])", re.IGNORECASE))
    for ko, en in _EN_UNITS.items()
]
_MONTHS = {
    name: n
    for n, names in enumerate(
        "january|jan february|feb march|mar april|apr may june|jun july|jul august|aug "
        "september|sept|sep october|oct november|nov december|dec".split(),
        1,
    )
    for name in names.split("|")
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_EN_DATE = re.compile(
    rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\s)?({_MONTH})\.?"
    r"(?:\s(\d{1,2})(?:st|nd|rd|th)?(?!\d))?(?:,?\s(\d{4}))?\b",
    re.IGNORECASE,
)
# 날 없이 쓴 달 — "may"·"march" 는 여느 말이기도 하므로 첫 글자가 대문자이고 앞말이 있을 때만
_EN_MONTH = re.compile(
    r"\b([Ii]n|[Ss]ince|[Uu]ntil|[Bb]y|[Ff]rom|[Tt]he|[Ll]ast|[Nn]ext|[Tt]his|[Ee]arly|[Ll]ate|[Mm]id)"
    r"[\s-]"
    rf"({'|'.join(n.capitalize() for n in sorted(_MONTHS, key=len, reverse=True))})\b(?!\s?\d)"
)
_MODEL_SCALE = re.compile(
    r"(?<![\d:])1\s?:\s?(\d{1,4})(?=[\s-]?(?:scale|축척|축소|모형|크기))", re.IGNORECASE
)
_DOTTED = re.compile(r"(?<![\d.])(\d{4})([-./])\s?(\d{1,2})\2\s?(\d{1,2})(?!\d)\.?")
# "`11) 350", "’38년까지" — 공공기관 보도자료가 해를 적는 꼴
_SHORT_YEAR = re.compile(r"(?<![\w`'’‘])[`'’‘]([0-4]\d)(?:년|(?=\)|\s?[~∼–]|\.\s?\d))")
_FIGURES = re.compile(r"(?<![가-힣])(한|두|세|네|\d)\s*자릿?\s*수")  # "두 자릿수"
_TRILLION = re.compile(  # "1.2조" — "근로기준법 1조" 의 조는 아니다
    rf"({_NUM})조(?!\s*[\d원달유파엔])(?=(?<=\.\d조)|(?<=\.\d\d조)|\s*(?:[.,)]|$|규모|투[입자]))"
)
_RANGE = re.compile(r"\s?(?:~|∼|〜|～|–|—|-|→|에서|부터|to|and)\s?")
_SCALED = re.compile(rf"[-±]?{_NUM}\s?[십백천]?")

# 동그라미 숫자·전각 숫자·로마 숫자
_SAME_SIZE = str.maketrans(
    {c: unicodedata.normalize("NFKC", c) for c in "①②③④⑤⑥⑦⑧⑨❶❷❸❹❺❻❼❽❾０１２３４５６７８９％"}
    | {"❶": "1", "❷": "2", "❸": "3", "❹": "4", "❺": "5", "❻": "6", "❼": "7", "❽": "8", "❾": "9"}
    | {chr(0x2160 + n): str(n + 1) for n in range(9)}
    | {chr(0x2170 + n): str(n + 1) for n in range(9)}
)
_WIDE = {"Ⅹ": "10", "Ⅺ": "11", "Ⅻ": "12", **{chr(0x2469 + n): str(n + 10) for n in range(11)}}


def _ko_big(m: re.Match[str]) -> str:
    """ "$1.5 billion" → "15억 달러"."""
    number, size = m[2] or m[4], (m[3] or m[5] or "").lower()
    money = _MONEY.get((m[1] or m[6] or "").lower(), "")
    whole = Fraction(number.replace(",", "")) * _SIZE[size]
    if whole.denominator != 1:
        return m[0]
    left, parts = int(whole), []
    for step, name in ((10**12, "조"), (10**8, "억"), (10**4, "만"), (1, "")):
        count, left = divmod(left, step)
        if count:
            parts.append(f"{count}{name}")
    return f"{' '.join(parts) or '0'} {money}".strip()


def _ko_money_after(m: re.Match[str]) -> str:
    """ "7.25 M€" → "725만 유로", "3.2 €/km" → "3.2 유로/km"."""
    if not m[2]:
        return f"{m[1]} {_MONEY[m[3]]}"
    before = _BIG.fullmatch(f"{m[3]}{m[1]} {m[2]}")
    done = _ko_big(before) if before else m[0]
    return m[0] if before and done == before[0] else done


_FRACTION = re.compile(r"\b(one|two|three|a)[\s-](third|quarter|fifth)s?\b", re.IGNORECASE)
_PARTS = {"a": 1, "one": 1, "two": 2, "three": 3, "third": 3, "quarter": 4, "fifth": 5}


def _ko_fraction(m: re.Match[str]) -> str:
    return f"{_PARTS[m[2].lower()]}분의 {_PARTS[m[1].lower()]}"


def _ko_dozen(m: re.Match[str]) -> str:
    return "6" if m[1] else str(12 * _WORDS.get((m[2] or "one").lower(), 1))


def _en_date(m: re.Match[str]) -> str:
    day, year = m[1] or m[3], m[4]
    if not (day or year):  # "may" 처럼 달이 아닐 수 있다
        return m[0]
    said = [f"{year}년"] if year else []
    said.append(f"{_MONTHS[m[2].lower()]}월")
    return " ".join([*said, f"{int(day)}일"] if day else said)


@lru_cache(maxsize=512)
def canonical(text: str) -> str:
    """수의 적는 법만 한 꼴로 맞춘 글. 다른 글은 그대로다."""
    text = re.sub(r"\d[\d,]{40,}", lambda m: m[0][:40], text)  # 수로 읽을 수 없는 숫자 더미
    text = _SPACED.sub(lambda m: re.sub(r"\s", "", m[1] or m[2]), text)
    text = _ALONE.sub(r"\1", text)
    text = values.in_korean(text.translate(_SAME_SIZE))
    for wide, digits in _WIDE.items():
        text = text.replace(wide, digits)
    text = _ROMAN_AT.sub(lambda m: str(_ROMAN[m[1]]), text)
    text = _PHASE.sub(lambda m: f"{_ROMAN.get(m[1].upper(), m[1])}단계", text)
    text = _NATIVE_AT.sub(lambda m: str(_NATIVE[m[1]]), text)
    text = _FIGURES.sub(
        lambda m: f"{ {'한': 1, '두': 2, '세': 3, '네': 4}.get(m[1], m[1]) }자릿수", text
    )
    text = _SHORT_YEAR.sub(r"20\1년", text)
    text = _DOTTED.sub(lambda m: f"{m[1]}년 {int(m[3])}월 {int(m[4])}일", text)
    text = _TRILLION.sub(r"\1조 원", text)
    text = re.sub(r"(?<![가-힣])한 해 전", "지난해", text)
    text = re.sub(r"(?<![가-힣])한 번 (?=충전)", "", text)  # "on a single charge"
    text = _MODEL_SCALE.sub(r"\1분의 1", text)
    if not re.search(r"[A-Za-z$€£¥㎞]", text):
        return text
    text = _FRACTION.sub(_ko_fraction, text)
    text = _EN_DATE.sub(_en_date, text)
    text = _EN_MONTH.sub(lambda m: f"{m[1]} {_MONTHS[m[2].lower()]}월", text)
    text = _DOZEN.sub(_ko_dozen, text)
    text = _OUT_OF.sub(lambda m: f"{_WORDS[m[1].lower()]} of {_WORDS[m[2].lower()]}", text)
    text = _WORD_AT.sub(lambda m: str(_WORDS[m[1].lower()]), text)
    text = _BIG.sub(_ko_big, text)
    text = _MONEY_AFTER.sub(_ko_money_after, text)
    text = _SPEED.sub(
        lambda m: m[0] if text[: m.start()].endswith("시속 ") else f"시속 {m[1]}km", text
    )
    for ko, at in _EN_AT:
        text = at.sub(ko, text)
    # "over 18 months" 는 그동안이지 18개월이 넘는다는 뜻이 아니다
    return re.sub(rf"\bover(?=\s(?:the\s\w+\s)?{_NUM}(?:개월|년|주|일|시간|분|초))", "during", text)


# ── 수 읽기 ───────────────────────────────────────────────
_TAIL = re.compile(r"([가-힣]+)|\s([가-힣]+|[A-Za-z]{2,})|([A-Za-z%°]+)")
_ENDING = re.compile(
    r"(?:은|는|이|가|을|를|의|에|에서|도|와|과|로|으로|만|부터|까지|보다|이며|며|이고|고|이다|다"
    r"|입니다|이라|라|인|이란|이었다|였다|에는|에도|씩|쯤|가량|정도|여|이상|이하|미만|초과|이내)+"
)


# 세는 말에 붙는 풀이말과 토 — "6본이지만" 의 단위는 "본" 이다. 이름씨의 끝일 수 있는 것("장애인"·
# "길이")은 앞이 한 글자일 때만 뗀다.
_ATTACHED = re.compile(
    r"(?<=[가-힣])(?:"
    r"이(?:지만|며|고|라고|라는|라서|라며|라|어서|었[가-힣]{1,3}|므로|거나|면|니|자|던|란|든|냐|래|기|지|다)"
    r"|(?<=[가-힣]{2})였[가-힣]{1,3}"
    r"|뿐(?:이다|만|인|이며|이고|이었다)?|부터(?:는|도)?|까지(?:는|도|만)?|에서(?:만|는|도)?|보다|마다"
    r"|씩|짜리|처럼|밖에|조차|마저|만(?:이|을|에|의|으로)|이상|이하|미만|초과|이내"
    r"|(?<=^[가-힣])(?:인데|인|임)"
    r")$"
)


def _unit_word(word: str, attached: bool) -> str:
    """ "본이지만" → "본", "마리가" → "마리"."""
    if attached and (bare := _ATTACHED.sub("", word)) != word:
        return bare
    return claims.stem(word)


_COIN_UNITS = frozenset({"유로", "달러"})
_COINS = ("파운드", "엔", "위안", "루블", "루피", "프랑")


def _yearlike(n: Fraction) -> bool:
    return n.denominator == 1 and 1900 <= n <= 2100


_LONGER = {"차": "원", "인": "치"}  # "3차원"·"4인치" 는 순서도 사람 수도 아니다


def _measures(text: str) -> tuple[edit_measures.Measure, ...]:
    """`edit_measures` 의 수. "7%/MWh" 는 비율로 읽고 나누는 단위는 `_alike` 가 본다."""
    return tuple(
        replace(m, unit="pct", value=m.raw)
        if m.unit.startswith("pct/")
        else replace(m, unit="", per="", value=m.raw, shown=m.shown[:-1].strip(), end=m.end - 1)
        if (more := _LONGER.get(m.shown[-1:])) and text.startswith(more, m.end)
        else m
        for m in edit_measures.measures(text)
    )


def _tail(text: str, m: edit_measures.Measure) -> tuple[str, str]:
    """단위를 모르는 수의 바로 뒷말 — (낱말, 붙은 글 그대로). "90마리가" → 마리."""
    if m.unit or not (at := _TAIL.match(text, m.end)):
        return "", ""
    if at[2] and (_yearlike(m.raw) or (m.value >= 10**4 and claims.stem(at[2]) not in _COINS)):
        return "", ""  # "2030 계획"·"3만 돌파"
    word = at[1] or at[2] or at[3] or ""
    if _ENDING.fullmatch(word):
        return "", ""
    word = _unit_word(word, bool(at[1]))[:10]
    return word, (" " if at[2] else "") + word


def _ranged(text: str, found: Sequence[edit_measures.Measure], n: int) -> str:
    """ "2026~2030년" 의 2026 처럼 뒤의 수와 단위를 함께 쓰는 수의 단위."""
    m = found[n]
    if m.unit or n + 1 == len(found):
        return ""
    after = found[n + 1]
    if after.unit == "year" and "→" in text[m.end : after.start] and not _yearlike(m.raw):
        return ""  # "2011년 350 → 2019년 90"
    if not after.unit or _RANGE.fullmatch(text[m.end : after.start]) is None:
        return ""
    unit = _SCALED.sub("", after.shown, count=1).strip()
    if m.value >= 10**4:  # "2,000억~1조 원"
        unit = re.sub(r"^[만억조].*?(?=[^\s\d만억조,.천백십])", "", unit)
    return unit


_Span = tuple[str, int, int, tuple[int, int]]


@lru_cache(maxsize=512)
def _numbers(text: str) -> tuple[_Span, ...]:
    """`canonical` 글의 수 — (표기, 시작, 끝, 조건을 찾을 수 있는 범위). 범위는 옆의 수를 넘지
    않는다."""
    found = _measures(text)
    spans: list[tuple[str, int, int]] = []
    whole = (*_DAY_OF.finditer(text), *_SHIFT.finditer(text), *_LAST_DAY.finditer(text))
    dates = [(m.start(), m.end()) for m in whole]
    spans += [(" ".join(text[s:e].split()), s, e) for s, e in dates]
    for n, m in enumerate(found):
        if any(s <= m.start and m.end <= e for s, e in dates):
            continue
        shown, end, start = " ".join(m.shown.split()), m.end, m.start
        if unit := _ranged(text, found, n):
            shown += unit
        elif not m.unit and (about := _ABOUT.match(text, m.end)):  # "30여 명" — "여" 는 조건이다
            shown += about[1]
        elif m.unit in _COIN_UNITS and (rate := _RATE.match(text, m.end)):
            shown, end = shown + rate[0], rate.end()
        elif said := _tail(text, m)[1]:
            shown += said
            end += len(said)
        elif m.unit and _AROUND.match(text, m.end):  # "7분대" 는 7분이 아니다
            shown, end = shown + "대", end + 1
        if text[:start].endswith("시속 ") and m.unit == "length":
            shown, start = f"시속 {shown}", start - 3
        spans.append((shown[:60], start, end))
    for at in (_FIGURES_OF, claims.KOREAN_NUMBER):
        for m in at.finditer(text):
            if not any(s < m.end() and m.start() < e for _, s, e in spans):
                spans.append((" ".join(m[0].split())[:60], m.start(), m.end()))
    spans.sort(key=lambda s: (s[1], s[2]))
    return tuple(
        (
            shown,
            start,
            end,
            (
                max((e for _, _, e in spans if e <= start), default=0),
                min((s for _, s, _ in spans if s >= end), default=len(text)),
            ),
        )
        for shown, start, end in spans
    )


_AROUND = re.compile(r"대(?:(?:로|에|의|까지|를|가|인|이다|였다)(?=\s|[.,]|$)|(?![가-힣]))")
_ABOUT = re.compile(r"여\s?(명|곳|개|건|대|종|회|년|시간|일|개월|개국|km|톤|원|배)")
_DAY_OF = re.compile(r"(?:(\d{4})년\s?)?(?<!\d)(\d{1,2})월\s?(\d{1,2})일(?!간)")
_SHIFT = re.compile(r"(?<!\d)\d조\s?\d교대")  # 돈이 아니다
_LAST_DAY = re.compile(r"(?<![가-힣])지난\s?\d{1,2}일(?!간|\s?동안)")  # 달은 발행일로 안다
_FIGURES_OF = re.compile(r"\d자릿수")


_IMPERIAL = re.compile(
    r"\d\s?(?:mph|mi|miles?|ft|feet|foot|in|inch(?:es)?|yd|yards?|lbs?|pounds?|°F|acres?)(?:\||$)",
    re.IGNORECASE,
)


def facts_in(*texts: str, conditions: Sequence[ConditionSpec] = ()) -> list[Fact]:
    """글에 있는 수와 단위, 조건 — 겹치지 않게. 같은 수라도 조건이 다르면 따로 담는다."""
    out: dict[tuple[str, tuple[str, ...]], Fact] = {}
    for text in (canonical(values.plain(t or "")) for t in texts):
        last: tuple[str, int, list[str]] = ("", 0, [])
        for shown, start, end, room in _numbers(text):
            found = _conditions(text, start, end, room, conditions)
            # "around 55 mph (88 km/h)" — 괄호에 바꿔 적은 같은 양에도 앞의 조건이 걸린다
            if _IMPERIAL.search(f"{last[0]}|{shown}") and text[last[1] : start].strip() == "(":
                found += [c for c in last[2] if c not in found]
            last = (shown, end, found)
            if (shown, tuple(found)) not in out:
                out[shown, tuple(found)] = Fact(text=shown, measure=split(shown), conditions=found)
            if len(out) >= MAX_FACTS:
                return list(out.values())
    return list(out.values())


def split(shown: str) -> Measure:
    """ "7만 km" → 7만 · km. 나눌 수 없으면("월 1회"·"절반"·"1월 6일") 통째로 값이다."""
    m = _SPLIT.fullmatch(shown)
    if m is None or len(m[1]) > 30 or len(m[2] or "") > 20 or _DAY_OF.fullmatch(shown):
        return Measure(value=shown[:30])
    return Measure(value=m[1].strip(), unit=(m[2] or "").strip())


def same_measure(a: Measure, b: Measure) -> bool:
    """띄어쓰기·자릿점이나 적는 법("시속 320km"·"320 km/h")만 다르면 같은 값이다."""
    if _squash(a.text) == _squash(b.text):
        return True
    said = canonical(a.text)
    whole = [n for n in _numbers(said) if (n[1], n[2]) == (0, len(said))]
    return bool(whole) and _same_number(whole[0][0], (b.text,))


def _squash(text: str) -> str:
    return re.sub(r"[\s,]", "", text)


# ── 견주기 ────────────────────────────────────────────────
# 셀 때 쓰는 말. 자료에 단위가 없거나 모르는 영문이면("12 trains") 이 가운데 무엇으로 세어도 된다
_COUNTS = frozenset(
    "곳 개 건 명 대 량 편성 종 회 칸 층 쪽 팀 단계 호선 등급 세 장 편 권 척 쌍 문 점 ord".split()
)


def _alike(text: str, m: edit_measures.Measure, hay: str, k: edit_measures.Measure) -> bool:
    ours, theirs = _RATE.search(text), _RATE.search(hay)
    if ours and (not theirs or theirs[1] != ours[1]):  # "7%/km" 는 "7%"·"7%/MWh" 가 아니다
        return False
    if m.unit and k.unit:
        return m.value == k.value and edit_measures.same_unit(m.unit, k.unit)
    if m.raw != k.raw:
        return False
    if _yearlike(m.raw) and {m.unit, k.unit} <= {"", "year"}:
        return True
    if m.value >= 10**8 and {m.unit, k.unit} == {"", "원"}:  # "1조 2,000억"
        return True
    theirs = _tail(hay, k)[0]
    foreign = not theirs or theirs.isascii()
    if m.unit:
        return not k.unit and foreign and m.unit in _COUNTS
    if k.unit:
        return False
    ours = _tail(text, m)[0]
    return ours[:2] == theirs[:2] or (bool(theirs) and foreign and bool(ours))


@lru_cache(maxsize=128)
def _pool(allowed: tuple[str, ...]) -> dict[Fraction, list[tuple[str, edit_measures.Measure]]]:
    out: dict[Fraction, list[tuple[str, edit_measures.Measure]]] = {}
    for text in allowed:
        for shown, *_ in _numbers(text):
            for k in _measures(shown):
                for n in {k.raw, k.value}:
                    out.setdefault(n, []).append((shown, k))
    return out


def _same_number(shown: str, allowed: tuple[str, ...]) -> bool:
    """이 수가 허용 글에 있는가 — 값과 단위가 모두 같아야 한다. 셀 수 없는 어림("수백 명")은 글자
    그대로 있어야 한다."""
    if claims.squash(shown) in {claims.squash(n) for a in allowed for n, *_ in _numbers(a)}:
        return True
    read = _measures(shown)
    pool = _pool(allowed)
    return bool(read) and all(
        any(_alike(shown, m, hay, k) for n in {m.raw, m.value} for hay, k in pool.get(n, ()))
        for m in read
    )


def _other_rate(text: str, start: int, shown: str, pool: tuple[str, ...]) -> bool:
    """ "km당 7%" 인데 자료에는 "7%/MWh" 뿐인가. 자료가 무엇으로 나눴는지 적지 않았으면 모른다."""
    ours = _RATE_BEFORE.search(text[max(0, start - 30) : start])
    if not ours:
        return False
    same = [n for a in pool for n, *_ in _numbers(a) if _same_number(shown, (n,))]
    rates = [m and m[1] for m in map(_RATE.search, same)]
    return bool(rates) and all(r and r != ours[1] for r in rates)


# 발행일의 날은 날짜로 쓴 때만 안다 — "6일 개통했다" 는 되고 "6일 걸렸다" 는 안 된다
_DAY_AT = re.compile(r"(?<![\d.,월])(?<!월\s)(\d{1,2})일(?=[\s,(]|자\s|에\s|부터\s)([^.\n]{0,40})")
_LASTING = re.compile(
    r"(?:자|에|부터)?[\s,]*(?:간|동안|만에|이내|이상|이하|째|뒤|후|전|정도|가량|마다|씩|안에|넘|걸|소요"
    r"|연장|단축|지연|늦|빨|앞당|일찍|줄|늘|차이|남|이어|계속|쉬|머물|더|덜|연속|내내|짜리|치)"
)
_HAPPENED = re.compile(
    r"발표|밝혔|밝힌|공개|개통|개최|열[렸린었]|시작|착수|체결|확정|선정|고시|공고|보도|전했|알렸"
    r"|내놓|내놨|시행|출범|배포|의결|통과|오전|오후|현지|개정|승인|맺었|마쳤|나왔|실렸|게재|출원"
)


# 발행 연·월은 발표했다는 뜻으로 쓴 때만 안다 — "2027년부터 운행한다"·"1월 개통한다고 밝혔다" 의
# 때는 자료에 있어야 한다
_MONTH_AT = re.compile(
    r"(?<!\d)(?:(\d{4})년(?:\s?(\d{1,2})월)?|(\d{1,2})월)(?!\s?\d)(?=[\s,(]|에\s)([^.\n]{0,40})"
)
_TOLD = re.compile(
    r"발표(?:했|한|됐|된)|밝혔|밝힌|공개(?:했|한|됐|된)|보도(?:했|한|됐|된)|내놓|내놨|배포(?:했|한|됐)"
    r"|고시(?:했|한|됐|된)|공고(?:했|한|됐|된)|게재|실렸|실린|전했|알렸|발간(?:했|한|됐|된)|출원(?:했|한|됐|된)"
)
_PLANNED = re.compile(
    r"개통|완공|준공|시행|도입|운행|착공|시작|목표|예정|계획|까지|이후|이전|전망|완료|투입|투자|가동|상용"
    r"|[다라]고|겠|적용|교체|출시|설치|건설|확대|기준|실적"
)


def _without_dates(text: str, dates: Sequence[SourceDate], hay: str) -> str:
    """발행일과 자료의 날짜로 확인되는 날짜를 지운 글."""
    known = {(d.value.year, d.value.month, d.value.day) for d in dates if d.precision == "day"}
    months = {(d.value.year, d.value.month) for d in dates}
    found = [(m[1], int(m[2]), int(m[3])) for m in _DAY_OF.finditer(hay)]
    full = {(m, d) for _, m, d in known} | {(m, d) for _, m, d in found}
    last = {int(n) for n in re.findall(r"지난\s?(\d{1,2})일", hay)}
    full |= {(m, n) for _, m, d in known for n in last if n <= d}  # "지난 9일" 은 그 달이다

    def whole(m: re.Match[str]) -> str:
        month, day = int(m[2]), int(m[3])
        if (month, day) not in full:
            return m[0]
        return "" if not m[1] or (int(m[1]), month, day) in known else f"{m[1]}년"

    def alone(m: re.Match[str]) -> str:
        said = int(m[1]) in {d for _, d in full}
        if said and not _LASTING.match(m[2]) and _HAPPENED.search(m[2]):
            return " " + m[2]
        return m[0]

    def published(m: re.Match[str]) -> str:
        year, month = m[1] and int(m[1]), (m[2] or m[3]) and int(m[2] or m[3])
        said = any(year in (None, y) and month in (None, n) for y, n in months)
        told = _TOLD.search(m[4])
        if said and told and not _PLANNED.search(m[4][: told.start()]):
            return " " + m[4]
        return m[0]

    return _MONTH_AT.sub(published, _DAY_AT.sub(alone, _DAY_OF.sub(whole, text)))


# "영국의 한 대학" 은 '한 대' 가 아니다
_SOME = re.compile(r"(?<![가-힣])한\s(?=대학|대기업|대도시|개발|건설|건물|주택|주민)")


_A_YEAR = re.compile(r"(?<![가-힣])한 해(?!\s?(?:동안|만|사이|전|뒤|앞|넘|걸))")  # "연간"
_OVER_HALF = re.compile(r"절반 이상|절반이 넘|절반을 넘")  # 자료의 58%


def unknown_numbers(
    text: str, allowed: Sequence[str], dates: Sequence[SourceDate] = ()
) -> list[str]:
    """글에 있으나 허용 글에 없는 수. `dates` 는 자료의 발행일(날이나 달까지 아는 것)."""
    pool = tuple(canonical(a) for a in allowed if a)
    if any(a.startswith(("연간", "매년", "해마다")) for a in pool):
        text = _A_YEAR.sub("", text)
    if any(m.unit == "pct" and 50 <= m.value < 67 for a in pool for m in _measures(a)):
        text = _OVER_HALF.sub("", text)
    text = _without_dates(canonical(_SOME.sub("어느 ", text)), dates, "\n".join(pool))
    rated = tuple(_RATE.sub("", a) for a in pool if _RATE.search(a))  # "7%/MWh" 는 "7%" 다
    out = [shown for _, shown in edit_measures.wrong(_plain_units(text), pool + rated)]
    said = edit_measures.IDIOM.sub(" ", text)
    out += [
        n
        for n, start, *_ in _numbers(said)
        if not _same_number(n, pool) or _other_rate(said, start, n, pool)
    ]
    seen: list[str] = []
    for n in out:  # 같은 수를 두 꼴로 말하지 않는다 ("90"·"90마리")
        if not any(claims.squash(n) in claims.squash(x) for x in seen):
            seen = [x for x in seen if claims.squash(x) not in claims.squash(n)] + [n]
    return seen


def _plain_units(text: str) -> str:
    """범위의 앞 수("2026~2030년")에도 단위를 붙인 글."""
    out, last = [], 0
    found = _measures(text)
    for n, m in enumerate(found):
        if unit := _ranged(text, found, n):
            out += [text[last : m.end], unit]
            last = m.end
    return "".join([*out, text[last:]])


def without_numbers(text: str) -> str:
    """수를 지운 글 — 이미 견준 수를 다른 검사가 다시 보지 않게."""
    text = canonical(text)
    out = list(text)
    for _, start, end, _ in _numbers(text):
        out[start:end] = " " * (end - start)
    return "".join(out)


# ── 조건 ─────────────────────────────────────────────────
_STOP = re.compile(r"[,.;:()\n·](?!\d)")
_SENTENCE = re.compile(r"[.!?](?:\s|$)|\n")
# 절이 바뀌는 이음말. "사고 "·"보고 " 같은 이름씨는 아니다
_JOINT = re.compile(
    r"(?:[았었였했됐렸쳤졌갔왔났]고|(?<=[가-힣])(?:하고|되고|이고|있고|없고|줄고|늘고|며|지만|는데)|으나)"
    r"[\s,]+"
)
# 아직 끝나지 않은 일이 이어지는 꼴 — "30% 줄이고 2곳을 늘릴 계획이다" 는 둘 다 계획이다
_GOING_ON = re.compile(r"(?<![았었였했됐렸쳤졌갔왔났사])(?:고|며|거나|면서)[\s,]+")
_DONE = re.compile(r"[았었였했됐렸쳤졌갔왔났뤘뒀꿨](?:다|고|으며|습니다|지만|는데)")
_DECIDED = re.compile(
    r"(?:정|확정|발표|제시|설정|수립|마련|공개|확인|소개|언급|보고)했|세웠|잡았|밝혔|내놨|내놓았|내걸었"
    r"|담았|삼았|말했|전했|나왔"
)
# 문장을 여는 말 — "In laboratory tests, …", "현장 시험에서는, …"
_OPENING = re.compile(
    r"\s*(?:(?:in(?!\s(?:addition|contrast|comparison|response|preparation|spite|light|line"
    r"|parallel)\b)|during|under|on(?!\scompletion\b)|at|based on|after)\s[^,;:]{1,80}"
    r"|[^,;:]{1,40}(?:에서는?|결과)),\s",
    re.IGNORECASE,
)
# "After laboratory tests, noise fell by 23%" — 여는 말 뒤에 결과가 나올 때만 시험의 결과다
_AFTER = re.compile(r"\s*after\s", re.IGNORECASE)
_RESULT = re.compile(
    r"(?<!\bthe )(?<!\ban )(?<!\ba )\b(?:fell|rose|dropped|declined|decreased|increased|grew"
    r"|improved|reduced|cut|found|showed|shown|measured|recorded|reached|achieved)\b",
    re.IGNORECASE,
)
_SPREADS = re.compile(r"(?:에서는?|결과|상|따르면)[\s,]")
_BEST = re.compile(
    r"(?:세계|국내|아시아|유럽|업계|역대|사상|전국)\s*$"
)  # "세계 최대" 는 한도가 아니다
_ELSEWHERE = re.compile(r"(?:의|에서|에서는|에|으로|규모|수준)\s")  # "최대 규모의 시험에서 120km"


def _found(word: str, text: str) -> re.Match[str] | None:
    """영문은 낱말째, 한글은 낱말의 첫머리에서("계약" 의 "약" 은 아니다). "ㄹ 계획" 은 "줄일 계획"·
    "할 계획" 처럼 앞말이 ㄹ 로 끝나는 꼴. "in * tests" 의 * 는 사이에 낀 두 낱말까지."""
    if word.startswith("ㄹ"):
        rest = r"\s*".join(map(re.escape, word[1:].split()))
        for m in re.finditer(rf"([가-힣])\s*{rest}", text):
            if (ord(m[1]) - 0xAC00) % 28 == 8:
                return m
        return None
    tail = r"(?![A-Za-z])" if word[-1].isascii() else ""
    said = re.escape(word).replace(r"\ \*\ ", r"\s(?:[A-Za-z-]+\s){0,2}")
    return re.search(rf"(?<![A-Za-z가-힣]){said}{tail}", text, re.IGNORECASE)


def _inside(word: str, text: str) -> bool:
    """뒤에 오는 말은 낱말 가운데여도 된다 — "감축하기로 했다"."""
    return (
        _found(word, text) is not None
        if word[0] == "ㄹ" or word.isascii()
        else re.sub(r"\s", "", word) in re.sub(r"\s", "", text)
    )


def _before(text: str, start: int, floor: int, reach: int) -> str:
    cut = max(floor, start - reach)
    said = _STOP.split(text[cut:start])[-1]
    cut = start - len(said)
    if cut > 0 and said[:1].strip() and text[cut - 1].isalpha():  # 낱말의 가운데에서 자르지 않는다
        said = "가" + said
    return said


def _bound(word: str, before: str, limit: bool) -> bool:
    """수 앞의 조건 말. `limit` 은 바로 그 수를 가리켜야 하는 말("최대"). 절이 바뀌었으면
    "시험에서"·"시험 결과" 처럼 뒤의 절에도 걸리는 꼴만."""
    m = _found(word, before)
    if m is None:
        return False
    if not limit:
        over = _JOINT.search(before, m.end())
        return over is None or _SPREADS.search(before[m.start() : over.start()]) is not None
    return not _BEST.search(before[: m.start()]) and not _ELSEWHERE.search(before[m.end() :])


def _next_to(words: Iterable[str], after: str) -> bool:
    near = after.lstrip()
    bare = re.sub(r"^[을를가]\s*", "", near)
    return any(x.startswith(w) for w in words for x in (near, bare))


def _going_on(text: str, end: int, reach: int) -> str:
    """수 뒤의 글 — 다음 수나 이음말에서 멈추되, 끝나지 않은 일이 이어지면 문장 끝까지."""
    whole = _SENTENCE.split(text[end : end + 160])[0]
    m = _GOING_ON.search(whole)
    if m and m.start() <= reach and not _DONE.search(whole[: m.start()]):
        return whole[m.end() :]
    return ""


def _rest(text: str, end: int) -> str:
    """문장의 남은 글 — "ran 148 km in 2 hours in tests" 의 끝말은 앞의 수 모두에 걸린다."""
    return _SENTENCE.split(text[end : end + 200])[0]


def _has(c: ConditionSpec, text: str, span: _Span) -> bool:
    """이 수에 조건 `c` 가 붙어 있는가. 자료를 읽을 때와 글을 볼 때 같은 잣대를 쓴다."""
    _, start, end, room = span
    after = _STOP.split(text[end : min(room[1], end + c.reach)])[0]
    if c.whole:  # "업체 발표에 따르면, …" 은 쉼표를 넘어 문장 모두에 걸린다
        sentence, at = _sentence(text, start)
        if any(_found(w, sentence[:at]) for w in c.before):
            return True
    if c.opening:
        sentence, at = _sentence(text, start)
        head = _OPENING.match(sentence[:at])
        if head and _AFTER.match(head[0]) and not _RESULT.search(sentence[head.end() :]):
            head = None
        if head and any(_found(w, head[0]) for w in c.before):
            return True
    return (
        (
            any(_bound(w, _before(text, start, room[0], c.reach), c.limit) for w in c.before)
            and not (c.ahead and _over(text, start, end))
        )
        or _next_to(c.attached, after)
        or any(_inside(w, after) for w in c.after)
        or any(_inside(w, _rest(text, end)) for w in c.after if w.startswith("in "))
        or (c.ahead and any(_inside(w, _going_on(text, end, c.reach)) for w in c.after))
    )


def _over(text: str, start: int, end: int) -> bool:
    """이미 끝난 일로 적었는가 — "목표를 30%로 정했다" 는 아니다."""
    clause, at = _clause(text, start, end)
    return bool(_DONE.search(clause[at:])) and not _DECIDED.search(clause[at:])


def _conditions(
    text: str, start: int, end: int, room: tuple[int, int], specs: Sequence[ConditionSpec]
) -> list[str]:
    return [c.id for c in specs if _has(c, text, ("", start, end, room))]


_YEARS = re.compile(
    r"(\d{4}년)(?:\s?\d{1,2}월)?\s?(?:부터|에서|~|∼|～|–)\s?(\d{4}년)(?:\s?\d{1,2}월)?(?:까지)?"
)


def _counted_years(text: str, facts: Sequence[Fact]) -> list[tuple[int, int]]:
    """ "2011년부터 2014년 2월까지" — 자료가 두 해를 모두 조건 없이도 적었으면 집계 기간의 연도다.
    같은 해에 하기로 한 다른 일의 "예정" 을 여기에 묻지 않는다."""
    plain = {f.text for f in facts if not f.conditions}
    return [m.span() for m in _YEARS.finditer(text) if m[1] in plain and m[2] in plain]


def lost_conditions(
    text: str, facts: Iterable[Fact], specs: Sequence[ConditionSpec], near: str = ""
) -> list[tuple[str, str]]:
    """글의 수에서 빠진 조건 — [(표기, 조건 이름)]. `near` 는 그 수와 함께 읽히는 글(큰 숫자
    옆의 제목).

    조건 말은 그 수와 같은 절에 있어야 한다. 자료에 같은 수가 조건을 달고 여러 번 나오면 그 가운데
    하나만 갖춰도 된다. 조건 없이도 한 번 나왔다는 까닭으로 봐주지는 않는다 — 어느 쪽을 옮긴 것인지
    알 수 없다."""
    by_id = {c.id: c for c in specs}
    facts = list(facts)
    bound = [f for f in facts if any(c in by_id for c in f.conditions)]
    if not bound:
        return []
    text, near = canonical(text), canonical(near)
    out: list[tuple[str, str]] = []
    counted = _counted_years(text, facts)
    for span in _numbers(text):
        if any(low <= span[1] < high for low, high in counted):
            continue
        missing = [
            [c for c in f.conditions if c in by_id and not _said(by_id[c], text, span, near)]
            for f in bound
            if _same_number(span[0], (canonical(f.text),))
        ]
        if missing and all(missing):
            fewest = min(missing, key=len)
            lost = [(span[0], by_id[c].label) for c in fewest]
            out += [x for x in lost if x not in out]
    return out


def _said(c: ConditionSpec, text: str, span: _Span, near: str) -> bool:
    _, start, end, room = span
    if _has(c, text, span) or _next_to(c.accept_attached, text[end:]):
        return True
    if any(_bound(w, _before(text, start, room[0], c.reach), True) for w in c.accept_before):
        return True
    for other in _numbers(near):  # 곁의 글에도 그 수가 있으면 거기서 본다
        if _squash(other[0]) == _squash(span[0]) and _said(c, near, other, ""):
            return True
    if near and any(_bound(w, near, c.limit) for w in (*c.before, *c.accept_before)):
        return True
    words = (*c.accept, *(() if c.limit else (*c.before, *c.after)))
    if near and any(_inside(w, near) for w in words):
        return True
    clause, at = _clause(text, start, end)
    if c.whole:
        clause, at = _sentence(text, start)
    if c.ahead:  # 앞으로의 일 — 이미 끝난 일로 적었으면 "계획에 따라" 가 앞에 있어도 빠진 것이다
        if any(_inside(w, clause[at:]) for w in words) or any(
            _inside(w, _going_on(text, end, 60)) for w in words
        ):
            return True
        return not _over(text, start, end) and any(_inside(w, clause[:at]) for w in words)
    if any(_inside(w, clause) for w in words):
        return True
    lead = _sentence(text, start)[0][: _sentence(text, start)[1]]  # "시험 결과 …했고 30% 줄었다"
    return any(
        re.search(rf"{re.escape(w)}[가-힣]{{0,4}}(?:에서|에서는|\s?결과|상)[\s,]", lead)
        for w in words
    )


def _sentence(text: str, start: int) -> tuple[str, int]:
    """그 수가 든 문장과, 그 안에서 수가 시작하는 자리."""
    low = max((m.end() for m in _SENTENCE.finditer(text) if m.end() <= start), default=0)
    high = next((m.start() for m in _SENTENCE.finditer(text) if m.start() >= start), len(text))
    return text[low:high], start - low


def _clause(text: str, start: int, end: int) -> tuple[str, int]:
    low, high = 0, len(text)
    for m in (*_STOP.finditer(text), *_JOINT.finditer(text)):
        if m.end() <= start:
            low = max(low, m.end())
        elif m.start() >= end:
            high = min(high, m.end())
    return text[low:high], start - low
