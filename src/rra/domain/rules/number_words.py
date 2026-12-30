"""말로 적은 수 읽기 (ADR 0137) — 순수 함수. 연구보고서의 규칙은 수를 모두 여기로 읽는다.

`edit_measures` 가 읽지 못하는 적는 방법을 읽을 수 있는 꼴로 바꾼 뒤 그것으로 읽는다.
- 열을 넘는 고유어("열한 곳" 11곳)와 자리 글자가 든 한자어("삼십 퍼센트" 30퍼센트)
- 해·반("세 해" 3년, "네 해 반" 4.5년, "1년 반" 1.5년)
- 이웃한 두 수("한두 명" 1~2명, "서너 곳" 3~4곳)
- 빠르기("초속 8미터"·"초당 8m" 8m/s, "시속 30킬로미터" 30km/h)
- 하루의 때("밤 11시" 23시, "새벽 4시" 4시, "자정" 0시)
- 이어 적은 기간("2분 10초" 130초, "1년 6개월" 18개월)과 들이("3리터" 3L)

단위 뒤에 조사가 아닌 말이 이어지면 수가 아니다 — "백분율"·"열분해"·"세분화"·"두 일정".
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from functools import lru_cache

from rra.domain.rules import edit_measures
from rra.domain.rules.edit_measures import Measure

_ONES = {"한": 1, "두": 2, "세": 3, "석": 3, "서": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6,
         "일곱": 7, "여덟": 8, "아홉": 9}  # fmt: skip
_TENS = {"열": 10, "스물": 20, "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70,
         "여든": 80, "아흔": 90}  # fmt: skip
_ONE = "다섯|여섯|일곱|여덟|아홉|한|두|세|석|네|넉"
_TEN = "|".join(_TENS)
_COUNTED = (
    r"(?:개소|개월|개년|개|곳|군데|건|회|번째|번|차례|명|사람|대|가지|종류|종|편성|칸|층|쪽|줄|시간|분기|분|초"
    r"|주일|주간|주|달|해|년|일|배|팀|가구|살|미터|퍼센트|톤)"
)
# 단위 뒤에 올 수 있는 말 — 조사와 "씩·가량·쯤". 다른 말이 이어지면 단위가 아니라 낱말의 앞머리다
_END = (
    r"(?:\s*반)?(?=(?:은|는|이|가|을|를|의|에|도|와|과|로|으로|만|만에|부터|까지|처럼|보다|마다|에서|에게|에는"
    r"|에도|에만|에서는|에서도|에서만|이나|나|이며|며|이고|고|이다|다|였다|이었다|였고|이었고|였으며|이었으며|인|인데|이라|라"
    r"|이라고|라고|임|입니다|이지만|지만|씩|가량|정도|쯤|여|만큼|밖에|뿐|간|째|당|이상|이하|이내|미만|초과|안에|동안|뒤|전|후"
    r"|중|짜리|분(?:의|도|을|은|이|만|씩)?|꼴|들|들이|들은|들의|들을)(?![가-힣])|[^가-힣]|$)"
)
_NATIVE = re.compile(
    rf"(?<![가-힣])(?:(?P<ten>{_TEN})\s?(?P<one>{_ONE})?|(?P<score>스무)|(?P<low>{_ONE}))"
    rf"(?P<gap>\s*)(?=(?P<unit>{_COUNTED}){_END})"
)
# 열까지는 `edit_measures` 도 읽는다 — 거기서 읽지 못하는 것만 바꾼다
_ONLY_HERE = ("해", "칸", "층", "편성", "군데", "종류", "줄", "톤", "미터")
# 고유어로 세지 않는 단위 — "두 일" 은 이틀이 아니라 일 둘이고, "세 분" 은 사람이다
_NEVER_NATIVE = ("일", "분", "초", "년")
_SINO_ONES = dict(zip("일이삼사오육칠팔구", range(1, 10), strict=True))
_SINO_PLACES = {"십": 10, "백": 100, "천": 1000}
_SINO = re.compile(
    r"(?<![가-힣\d])(?P<sino>[일이삼사오육칠팔구]?[십백천만][일이삼사오육칠팔구십백천만]{0,7})(?P<gap>\s*)"
    r"(?=(?:퍼센트|프로(?![그젝세토])|개소|개월|개년|개(?![발선통량편념방정시입최])|곳|건(?![물설강축전])"
    r"|회(?![의사전복선])|명(?![령칭확])|대(?![비상형책부중응기안])|년|일(?![반부정시])|시간|분(?![야의류석])|초(?![기과안])"
    rf"|미터|킬로미터|킬로그램|킬로|센티미터|센티|밀리미터|밀리|리터|톤|원(?![인칙격자본활료형문리])){_END}|%)"
)
_ONLY_ONES = re.compile(
    r"(?<![가-힣\d])(?P<sino>[일이삼사오육칠팔구])(?P<gap>\s*)(?=퍼센트|프로(?![그젝세토]))"
)
_PAIRS = {"한두": (1, 2), "두세": (2, 3), "두서너": (2, 4), "서너": (3, 4), "너댓": (4, 5),
          "네댓": (4, 5), "네다섯": (4, 5), "대여섯": (5, 6), "예닐곱": (6, 7), "일고여덟": (7, 8),
          "여덟아홉": (8, 9)}  # fmt: skip
_PAIR = re.compile(
    rf"(?<![가-힣])({'|'.join(sorted(_PAIRS, key=len, reverse=True))})\s*(?={_COUNTED})"
)
_WHOLE = r"\d[\d,]*"
_HALF = re.compile(
    rf"({_WHOLE})\s*(년|개월|달|주|일|시간|분|배|개|명|톤|미터|m|km)\s*반(?![가-힣]{{2}}|기|복|응|면)"
)
_AND_HALF = re.compile(r"\s*반(?![가-힣]{2}|기|복|응|면)")
_YEARS = re.compile(r"(\d+)\s*해(?![가-힣]*[결당석설외양])")
_TIME = {"초": "s", "분": "min", "시": "h", "시간": "h"}
_SPANS = {"년": ("개월", 12), "주": ("일", 7), "일": ("시간", 24), "시간": ("분", 60),
          "분": ("초", 60)}  # fmt: skip
_SPAN = re.compile(
    r"(?<![\d.,])(\d[\d,]*)\s*(년|주|일|시간|분)\s*(\d{1,2}(?:\.\d+)?)\s*(개월|일|시간|분|초)"
    r"(?![가-힣]{0,1}[기당째]|의|\s*\d)"
)
_LITER = re.compile(r"(?<=\d)\s*(밀리|킬로)?리터(?!러시)")
_HALF_YEAR = re.compile(r"(?<![가-힣])반년(?!도)")
_DEGREES = re.compile(r"(?<=\d)도로(?=\s+[유맞낮높올내떨설조기데식])")  # 길이 아니라 온도
_LENGTHS = {"세제곱미터": "m3", "제곱미터": "m2", "밀리미터": "mm", "센티미터": "cm",
            "킬로미터": "km", "미터": "m", "킬로그램": "kg", "그램": "g", "톤": "t", "리터": "L",
            "킬로": "km"}  # fmt: skip
_UNIT = "|".join(_LENGTHS) + r"|mm|cm|km|kg|mL|ml|m3|m2|㎜|㎝|㎞|㎥|㎡|m|t|g|L"
_SPEED = re.compile(
    rf"(?:(?:매\s*)?(?P<per>초|분|시간)\s*당|(?P<of>초|분|시)속)\s*(?P<lead>(?:약|평균|최대)\s*)?"
    rf"(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>{_UNIT})(?![A-Za-z/]|당)"
)
_CLOCK = re.compile(
    r"(?<![가-힣])(?P<part>오전|오후|새벽|아침|낮|저녁|밤|심야)\s*(?P<h>\d{1,2})\s*시(?!간)"
)
_CLOCK_WORD = re.compile(
    r"(?<![가-힣])(?P<part>오전|오후|새벽|아침|낮|저녁|밤|심야)\s*"
    r"(?P<h>열두|열한|열|아홉|여덟|일곱|여섯|다섯|네|세|두|한)\s*시(?!간)"
)
_NOON = re.compile(r"(?<![가-힣])(자정|정오)(?=\s*(?:까지|부터|에|을|이|무렵|전|후|쯤|[,.~]|$))")


def _native(m: re.Match[str]) -> str:
    if m["unit"] in _NEVER_NATIVE:
        return m[0]
    if m["score"]:
        return "20"
    if m["ten"]:
        return str(_TENS[m["ten"]] + _ONES.get(m["one"] or "", 0))
    if m["low"] in ("석", "넉"):
        return str(_ONES[m["low"]])
    halved = _AND_HALF.match(m.string, m.end() + len(m["unit"])) is not None
    if not (halved or m["unit"] in _ONLY_HERE) or (
        m["low"] == "한" and m["unit"] in ("해", "층", "일")
    ):
        return m[0]  # "한 해에" 는 "해마다" 이기도 하다
    return str(_ONES[m["low"]])


def _sino(m: re.Match[str]) -> str:
    if len(m["sino"]) == 1 and not m["gap"]:
        return m[0]  # "만회"·"천명"·"백대" — 붙여 쓴 한 글자는 낱말일 때가 많다
    total, block, one = 0, 0, 0
    for ch in m["sino"]:
        if ch in _SINO_ONES:
            one = _SINO_ONES[ch]
        elif ch == "만":
            total += ((block + one) or 1) * 10_000
            block, one = 0, 0
        else:
            block += (one or 1) * _SINO_PLACES[ch]
            one = 0
    return str(total + block + one)


def _half(m: re.Match[str]) -> str:
    unit = "개월" if m[2] == "달" else m[2]
    return f"{m[1]}.5{unit}"


def _speed(m: re.Match[str]) -> str:
    unit = _LENGTHS.get(m["unit"], m["unit"])
    return f"{m['lead'] or ''}{m['n']}{unit}/{_TIME[m['per'] or m['of']]}"


def _hour(part: str, hour: int) -> int:
    if part in ("오후", "저녁") and hour < 12:
        return hour + 12
    if part in ("낮",) and hour < 7:
        return hour + 12
    if part in ("밤", "심야"):
        return 0 if hour == 12 else hour + 12 if 5 < hour < 12 else hour
    if part in ("오전", "새벽") and hour == 12:
        return 0
    return hour


def _clock(m: re.Match[str]) -> str:
    said = m["h"]
    hour = int(said) if said.isdigit() else 0
    if not hour:
        hour = 10 + _ONES[said[1:]] if len(said) > 1 and said[0] == "열" else _ONES.get(said, 10)
    return f"{_hour(m['part'], hour)}시"


def _span(m: re.Match[str]) -> str:
    small, size = _SPANS[m[2]]
    if m[4] != small or (m[2] == "년" and int(m[1].replace(",", "")) > 100):
        return m[0]
    n = Fraction(m[1].replace(",", "")) * size + Fraction(m[3])
    return f"{int(n) if n.denominator == 1 else float(n)}{small}"


def _liter(m: re.Match[str]) -> str:
    return "mL" if m[1] == "밀리" else "kL" if m[1] else "L"


_STEPS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (_CLOCK, _clock),
    (_CLOCK_WORD, _clock),
    (_NOON, lambda m: "0시" if m[1] == "자정" else "12시"),
    (_PAIR, lambda m: "{}~{}".format(*_PAIRS[m[1]])),
    (_NATIVE, _native),
    (_SINO, _sino),
    (_ONLY_ONES, lambda m: str(_SINO_ONES[m["sino"]])),
    (_YEARS, lambda m: f"{m[1]}년"),
    (_HALF, _half),
    (_SPAN, _span),
    (_LITER, _liter),
    (_HALF_YEAR, lambda m: "6개월"),
    (_DEGREES, lambda m: "도 로"),
    (_SPEED, _speed),
)


def _apply(
    text: str, back: list[tuple[int, int]], pattern: re.Pattern[str], make: Callable
) -> tuple[str, list[tuple[int, int]]]:
    """바꾼 글과, 바꾼 글의 글자마다 처음 글의 (처음, 끝) 자리."""
    out: list[str] = []
    spots: list[tuple[int, int]] = []
    last = 0
    for m in pattern.finditer(text):
        new = make(m)
        if new == m[0]:
            continue
        out += [text[last : m.start()], new]
        spots += back[last : m.start()]
        spots += [(back[m.start()][0], back[m.end() - 1][1])] * len(new)
        last = m.end()
    if not last:
        return text, back
    return "".join([*out, text[last:]]), spots + back[last:]


_HINT = re.compile(
    r"[십백천만]|[한두세석네넉섯곱덟홉열스른흔쉰순든너댓]|속|당|반|시|자정|정오|해|퍼센트|프로|분|개월|리터|도로"
)


@lru_cache(maxsize=2048)
def _read(text: str) -> tuple[str, tuple[tuple[int, int], ...] | None]:
    if not _HINT.search(text):
        return text, None
    made, back = text, [(i, i + 1) for i in range(len(text))]
    for pattern, make in _STEPS:
        made, back = _apply(made, back, pattern, make)
    return made, None if made == text else tuple(back)


def plain(text: str) -> str:
    """말로 적은 수를 숫자로 바꾼 글 — 견주는 데만 쓴다."""
    return _read(text)[0]


_AFTER = re.compile(_END)
_WORDS = ("세대", "한대")  # 붙여 쓰면 수가 아니다


def _real(text: str, m: Measure) -> bool:
    """ "두 건물"·"세 개선" 처럼 낱말의 앞머리를 단위로 읽은 것이 아닌가."""
    if not m.native or m.shown == "절반":
        return True
    return m.shown not in _WORDS and _AFTER.match(text, m.end) is not None


@lru_cache(maxsize=2048)
def measures(text: str) -> tuple[Measure, ...]:
    """글에 적힌 수 — 자리와 글자는 적힌 그대로의 것이다."""
    made, back = _read(text)
    if back is None:
        return tuple(m for m in edit_measures.measures(text) if _real(text, m))
    out = []
    for m in edit_measures.measures(made):
        if m.start >= m.end or not _real(made, m):
            continue
        start, end = back[m.start][0], back[m.end - 1][1]
        out.append(replace(m, start=start, end=end, shown=text[start:end].strip()))
    return tuple(out)


def clocks(text: str) -> tuple[frozenset[int], frozenset[int]]:
    """(오전·오후를 말한 시각, 말하지 않은 시각)."""
    made = _CLOCK_WORD.sub(_clock, text)
    named = [_hour(m["part"], int(m["h"])) for m in _CLOCK.finditer(text)]
    named += [int(m[0][:-1]) for m in re.finditer(r"\d+시(?!간)", made) if m[0] not in text]
    rest = _CLOCK.sub(" ", _CLOCK_WORD.sub(" ", text))
    bare = [int(m[1]) for m in re.finditer(r"(?<!\d)(\d{1,2})\s*시(?![간설행험스작점범])", rest)]
    return frozenset(named), frozenset(bare)
