"""말로 적은 수 읽기 (ADR 0137) — 순수 함수. 연구보고서의 규칙은 수를 모두 여기로 읽는다.

`edit_measures` 가 읽지 못하는 적는 방법을 읽을 수 있는 꼴로 바꾼 뒤 그것으로 읽는다.
- 열을 넘는 고유어("열한 곳" 11곳)와 자리 글자가 든 한자어("삼십 퍼센트" 30퍼센트)
- 해·반("세 해" 3년, "네 해 반" 4.5년, "1년 반" 1.5년)
- 이웃한 두 수("한두 명" 1~2명, "서너 곳" 3~4곳)
- 빠르기("초속 8미터"·"초당 8m" 8m/s, "시속 30킬로미터" 30km/h)
- 하루의 때("밤 11시" 23시, "새벽 4시" 4시, "자정" 0시)
- 이어 적은 기간("2분 10초" 130초, "1년 6개월" 18개월)과 들이("3리터" 3L)

단위 뒤에 무엇이 이어지든 **수로 읽는다**("열한 곳뿐이다"·"다섯 시간이므로") — 조사와 활용은 끝없이
이어져서 허용할 꼴을 늘어놓으면 빠진 꼴의 수를 말없이 놓친다. 막는 것은 단위로 시작하는 보통 낱말
(`_WORDS_AFTER`: "두 건물"·"세 분류"·"열 배출")뿐이고, 헷갈리면("세 회로") 수로 읽어 표시되게 한다.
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
    r"|주일|주간|주|달|해|년|일|배|팀|가구|살|미터|퍼센트|톤|단계|등급|량|세트|마리|켤레|그루|쌍)"
)
# 단위로 시작하는 보통 낱말 — 단위 뒤에 이 글자가 이어지면 수가 아니다("건" 뒤의 "물"은 "건물").
# 조사·활용으로도 읽히는 꼴("회의"·"배정도"·"번지만")은 넣지 않거나 그 꼴만 뺀다
_WORDS_AFTER = {
    "개소": "식",
    "개": (
        "발|선|통|량|편|념|방|정(?!도)|시|입(?!니)|최|별|요|괄|성|체|폐|찰|축|화"
        "|조(?!차)|혁|관|교|구부|구간|구리|설|막|수대|인[별적용]|소식"
    ),
    "곳": "곳",
    "건": (
        "물|설|강|축|전[하지성한]|널|조(?!차)|반|의[안서함하했]|의사항|식|망|답|평|재|초[가석지]"
    ),
    "회": (
        "사|전(?!에|부|까|의)|복|선|의[실록체장]|원|수|피|계|관|신|화|색|식|생|담"
        "|동(?!안)|귀|고록|로[판기]|로도[를가]"
    ),
    "번": "호|역|갈아|거[로롭]|식|잡|화[가한]|지(?!만)|개|성|안(?![에으팎])",
    "차례": "차례",
    "명": "령|칭|확|시|단|세|목|제|소|백|예(?!요)|절|함|암|판|료|패|색|도[를가]|사",
    "대": (
        "비|상|형|책|부(?!터)|중교|중화|중매|중적|응|기|안(?!팎)|표|학|회|체|규|륙|조(?!차)"
        "|역|장|피|합|여[소품함료금한했하]|화|리|사|다수|략|신|개|구경|구간|구역"
        "|전[시역]|지[를은는가의]|칭|출|량|폭|등|립|금|목|담|차|교|로변|설|입(?!니)|행"
        "|변|답|수[로의]|도시|처(?!럼)|분류|열|용|손|류|각|원|검|추|패|퇴|항|웅"
    ),
    "가지": "런|치[기를는]|각색",
    "종": "료|합|점|단|사|목|속|이[컵접]|이상자|로구|전[의에]|결|래|횡|교|량|양|자|잡|착",
    "편성": "표|안(?![에으팎])|하(?!고)|된|되|한|했|할|함",
    "칸": "막이|칸",
    "층": "위|계|고[를는가]|층|수[를가는]|상|류",
    "쪽": "문|방|매|지[를는가]|파",
    "줄": "기|눈|넘|자[를는]|거리|였|어|여|무늬|곧|줄|타|이[는려]|이기[는를]|인다|도록",
    "시간": "표|대(?!로)|제|외|적|급|차|강사",
    "분기": "점|기|선",
    "분": (
        "야|류|석|포|할|산|과위|과장|과별|리|량|배|해|화|진|말|무|명|사|쇄|실|위기|수대"
        "|비|담|기점|기기|권|율|양|자|출"
    ),
    "초": (
        "기|과|안(?![에으팎])|래|점|음|록|반|고[를층속압]|미세|대형|속|지일관|저|등|석|순|행|벌"
    ),
    "주간": "지|보고|회의|업무|계획",
    "주": (
        "요|변|행|민|차|된|기|제|체|택|장|의사항|의[보점력문하해할]|문|말|소|관|최"
        "|거(?!든|나)|식|유|방|목|입(?!니)|석|범|축|력|류|파|인공|연|황|철|물|자"
        "|야[간로]|년|전자|전원|무|사|어(?!서)|형|름|머니|먹|도[적로권]|안점|효|워|둔"
        "|가[를는]"
    ),
    "달": "리|성|걀|력|하[다며]|아|러|래|빛|구|콤|팽|갑",
    "해": (
        "석|결|당|설|외|양|안(?!팎)|상|소|제|체|지[하한된]|동[하]|충|발|명|법|역|독|답"
        "|저|변|킹|수[욕면]|빙|풍|협"
    ),
    "년": "월|도[별식]",
    "일": (
        "반|부(?!터)|정(?!도)|시|괄|관|본|상|률|치(?!고)|체|월|요일|자리|조량"
        "|으[켜킨키]|기|지를|손|회|터|감|꾼|어|방|몰|출|련|종|곱"
    ),
    "배": (
        "출|수(?!의)|치(?!고)|선|관|터|차|포|달|정(?!도)|분|전(?!에|까|부)|기|경|열|합"
        "|제|급|너|려|송|낭|척|점|상|우|추|구"
    ),
    "팀": "장|원|워크",
    "가구": "점|류|업",
    "살": "균|수[차기]|포|펴|핀|피|펼|폈|리[는고]|아|림|짝|얼|충",
    "등급": "제|표",
    "쌍": "방|둥|용|안경",
    "미터": "기[를가]|법",
    "톤": "백",
    "프로": "그|젝|세|토",
    "원": (
        "칙|격|자|본|활|료|형|문|리|가(?!량)|금|단|소|통|점|래|심|판|고[를는]|만하|동력"
        "|상|인[을은]|천|유|예(?!요)"
    ),
}
_END = (
    "(?!"
    + "|".join(f"(?<={unit})(?:{words})" for unit, words in _WORDS_AFTER.items())
    # "십 분의 일" — 나눈 몫이지 시간이 아니다
    + r"|(?<=분)의\s*(?:\d|[일이삼사오육칠팔구](?:[을를은는이가도로에의]|[^가-힣]|$)))"
)
_NATIVE = re.compile(
    rf"(?<![가-힣])(?:(?P<ten>{_TEN})\s?(?P<one>{_ONE})?|(?P<score>스무)|(?P<low>{_ONE}))"
    rf"(?P<gap>\s*)(?=(?P<unit>(?>{_COUNTED})){_END})"
)
# 열까지는 `edit_measures` 도 읽는다 — 거기서 읽지 못하는 것만 바꾼다
_ONLY_HERE = tuple(
    "해 칸 층 편성 군데 종류 줄 초 톤 미터 팀 종 쪽 가구 살 분기 번째 개년 단계 등급 량 세트 마리"
    " 켤레 그루 쌍".split()
)
# "한 해에" 는 "해마다", "한 쪽" 은 어느 편, "한 단계 높다" 는 견준 말이기도 하다
_NOT_ONE = ("해", "층", "일", "쪽", "분기", "단계", "등급")
_APART = ("종", "쪽")  # 붙여 쓰면 다른 낱말이다 — "세종"·"한쪽"
# 열까지는 고유어로 세지 않는 단위 — "두 일" 은 이틀이 아니라 일 둘이고, "세 분" 은 사람이다
_RARELY_NATIVE = ("일", "분", "년")
_TROPICS = re.compile(r"열대(?=[야성어]|\s*(?:지방|기후|우림|저기압|식물))")
_LASTING = re.compile(
    r"간(?![가-힣])|\s*(?:동안|만에|이내|안[에팎]|마다|뒤|후|간격|걸[리렸]|정도|쯤|가량|남짓"
    r"|이상|이하|미만|넘|짜리)"
)  # "다섯 분 동안"
_SINO_ONES = dict(zip("일이삼사오육칠팔구", range(1, 10), strict=True))
_SINO_PLACES = {"십": 10, "백": 100, "천": 1000}
_SINO = re.compile(
    r"(?<![가-힣\d])(?P<sino>[일이삼사오육칠팔구]?[십백천만][일이삼사오육칠팔구십백천만]{0,7})(?P<gap>\s*)"
    r"(?=(?P<unit>(?>퍼센트|프로|개소|개월|개년|개|곳|건|회|명|대|년|일|시간|분기|분|초|번째|번|배|사람|가구|가지"
    r"|종류|종|편성|칸|층|쪽|줄|주일|주간|주|팀|살|단계|등급|량|세트|마리|켤레|그루|쌍"
    rf"|미터|킬로미터|킬로그램|킬로|센티미터|센티|밀리미터|밀리|리터|톤|원){_END})|%)"
)
# 붙여 쓴 한 글자가 단위와 함께 다른 낱말인 것 — "만회하였다"·"천명을 밝혔다"·"십분 살렸다"
_JOINED = re.compile(
    r"만회|만일(?!간|\s*(?:동안|만에))|만년(?!간|\s*(?:동안|만에))|만개(?=[하한했]|\s*시기)|천명(?=\s*(?:[하한했할]|때문))"
    r"|십분(?!간|에|이|\s*(?:동안|만에|이내|안에|마다|뒤|후|걸|간격))|[백천만]분(?=[율위]|\s(?!\s*(?:동안|만에|이내|안에|뒤|후|걸)))|천대(?=[하받시])"
    r"|만대에\s*걸|백일[장해홍몽]|천일염|만원(?=\s*(?:버스|열차|전동차|지하철|사례))"
)
_ONE_WORD = ("주", "종", "살", "량", "칸", "층", "쪽", "줄", "쌍")  # "만주"·"백주"·"천층"
_ONLY_ONES = re.compile(
    r"(?<![가-힣\d])(?P<sino>[일이삼사오육칠팔구])(?P<gap>\s*)(?=퍼센트|프로(?![그젝세토]))"
)
_PAIRS = {"한두": (1, 2), "두세": (2, 3), "두서너": (2, 4), "서너": (3, 4), "너댓": (4, 5),
          "네댓": (4, 5), "네다섯": (4, 5), "대여섯": (5, 6), "예닐곱": (6, 7), "일고여덟": (7, 8),
          "여덟아홉": (8, 9)}  # fmt: skip
_PAIR = re.compile(
    rf"(?<![가-힣])({'|'.join(sorted(_PAIRS, key=len, reverse=True))})\s*(?={_COUNTED})"
)
# "50년 반복"·"2개 반응" — "두 시간 반이었다"·"1년 반까지" 의 반이 아니다
_NOT_HALF = (
    "[기복응면대경사영환품발납송입출년포론원장향짝려죽값액숙감문칙목전투]|도체|드시|지름|자동|제품"
)
_WHOLE = r"\d[\d,]*"
_HALF = re.compile(
    rf"({_WHOLE})\s*(년|개월|달|주|일|시간|분|배|개|명|톤|미터|m|km)\s*반(?!{_NOT_HALF})"
)
_INTO = re.compile(r"로(?![가-힣])")
_AND_HALF = re.compile(rf"\s*반(?!{_NOT_HALF})")
_YEARS = re.compile(r"(\d+)\s*해(?![가-힣]*[결당석설외양])")
_TIME = {"초": "s", "분": "min", "시": "h", "시간": "h"}
_SPANS = {"년": ("개월", 12), "주": ("일", 7), "일": ("시간", 24), "시간": ("분", 60),
          "분": ("초", 60)}  # fmt: skip
_SPAN = re.compile(
    r"(?<![\d.,])(\d[\d,]*)\s*(년|주|일|시간|분)\s*(\d{1,2}(?:\.\d+)?)\s*(개월|일|시간|분|초)"
    r"(?![가-힣]{0,1}[기당째]|의|\s*\d)"
)
_KINDS = re.compile(
    r"(?<=\d)\s*종(?=이(?![컵접]|상자))"
)  # `edit_measures` 는 "3종이" 를 종이로 본다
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
_NOON = re.compile(
    r"(?<![가-힣])(자정(?!\s*(?:작용|능력|노력|기능|활동|결의))|정오(?![표각]|\s*(?:확인|수정)))"
)


def _several(n: int, unit: str) -> str:
    """ "두 분기" 는 "2분기"(둘째 분기)가 아니라 "2개 분기" 다."""
    return f"{n}개" if unit == "분기" else str(n)


def _native(m: re.Match[str]) -> str:
    if m["unit"] in _RARELY_NATIVE and m["low"]:
        if m["unit"] != "분" or not _LASTING.match(m.string, m.end() + 1):
            return m[0]
        return str(_ONES[m["low"]])
    if _TROPICS.match(m.string, m.start()):
        return m[0]
    if m["score"]:
        return "20"
    if not m["gap"] and (m["low"] and m["unit"] in _APART or m[0] + m["unit"] == "열량"):
        return m[0]
    if m["ten"]:
        return _several(_TENS[m["ten"]] + _ONES.get(m["one"] or "", 0), m["unit"])
    if m["low"] in ("석", "넉"):
        return str(_ONES[m["low"]])
    halved = _AND_HALF.match(m.string, m.end() + len(m["unit"])) is not None
    # "세 배로"·"두 대로" 는 `edit_measures` 가 읽지 않는다
    into = _INTO.match(m.string, m.end() + len(m["unit"])) is not None
    if not (halved or into or m["unit"] in _ONLY_HERE) or (
        m["low"] == "한" and m["unit"] in _NOT_ONE
    ):
        return m[0]
    return _several(_ONES[m["low"]], m["unit"])


def _sino(m: re.Match[str]) -> str:
    unit = m["unit"] or ""
    if _JOINED.match(m.string, m.start()) or (
        m["sino"] in ("백", "천", "만") and not m["gap"] and unit in _ONE_WORD
    ):
        return m[0]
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
    return _several(total + block + one, unit)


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


# "1천2백 원"·"3만5천 명" 가운데 `edit_measures` 가 잇지 못하는 것
_PLACES = re.compile(r"(?<![\d.,가-힣])(\d)\s*천\s*(\d)\s*백(?:\s*(\d)\s*십)?(?!\d|[가-힣]*분의)")


def _places(m: re.Match[str]) -> str:
    return str(int(m[1]) * 1000 + int(m[2]) * 100 + int(m[3] or 0) * 10)


# "3개 팀" = "세 팀" — 제 이름이 곧 세는 말인 것. 분기는 "3분기"(셋째 분기)가 따로 있어 뺀다
_OWN_UNIT = re.compile(rf"(?<=\d)\s*개\s*(?=(?:팀|단계|등급|세트|가구|층|칸|줄|편성|쌍){_END})")


_OWN_UNIT_WORD = re.compile(_OWN_UNIT.pattern.replace(r"\d", "[한두세네섯곱덟홉열]"))  # "세 개 팀"
_STEPS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (_PLACES, _places),
    (_CLOCK, _clock),
    (_CLOCK_WORD, _clock),
    (_NOON, lambda m: "0시" if m[1] == "자정" else "12시"),
    (_OWN_UNIT_WORD, lambda m: " "),
    (_PAIR, lambda m: "{}~{}".format(*_PAIRS[m[1]])),
    (_NATIVE, _native),
    (_SINO, _sino),
    (_ONLY_ONES, lambda m: str(_SINO_ONES[m["sino"]])),
    (_YEARS, lambda m: f"{m[1]}년"),
    (_HALF, _half),
    (_SPAN, _span),
    (_OWN_UNIT, lambda m: ""),
    (_KINDS, lambda m: "종류"),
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
    r"[십백천만]|[한두세석네넉섯곱덟홉열스른흔쉰순든너댓]|속|당|반|시|자정|정오|해|퍼센트|프로|분|개월|리터|도로|종이|개"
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
    if _TROPICS.match(text, m.start):
        return False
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
