"""글에 수·금액이 들어 있는가 (ADR 0119) — AI 품목·산출근거 제안을 거르는 엄격한 판정. 순수 함수.

`invented_claims.korean_numbers` 는 "지어낸 수치"를 찾는 규칙이라 헷갈리는 꼴을 봐준다. 여기서는
소유자 요구("금액·단가·수량은 만들지 말 것")라 **수로 읽힐 수 있으면** 수로 본다.

방법: ① 글을 편다(HTML 표기·전각·보이지 않는 글자, "두-대"처럼 기호로 쪼갠 꼴은 붙인 글도 본다)
② 수처럼 생겼지만 흔한 낱말인 것(`HOMOGRAPHS` — 세대·사인·오차 …)을 가린다. 뒤에 온 말이 수로 읽게
하면("세대 구입"·"오일간") 가리지 않는다 ③ 수 × 단위 × 끝맺음을 붙여 쓴 꼴·띄어 쓴 꼴로 찾는다.
"""

from __future__ import annotations

import html
import re
import unicodedata

from rra.domain.rules.invented_claims import korean_numbers

# ── 낱말 ──────────────────────────────────────────────────
_START = r"(?<![가-힣])"
_DIGIT = "일이삼사오육칠팔구"
_BIG = "십백천만억"  # "조" 는 "구조"·"조건" 과 헷갈려 금액 쪽("조 원")에서만 본다
# 끝맺음 — 조사·덧붙는 말이 이어지거나 낱말이 끝나야 단위로 본다("세 장비"·"열 분포"는 아니다)
_END = (
    r"(?=(?:은|는|이|가|을|를|의|에|도|와|과|로|으로|만|씩|가량|정도|이나|마다|쯤|이상|이하|이내|미만"
    r"|까지|부터|당|여|짜리|간|동안|남짓|째|치)|분(?![가-힣])|[^가-힣]|$)"
)
# 고유어·한자어 어느 쪽 수 뒤에나 오는 단위 — 붙여 써도 헷갈리지 않는다
_CLEAR = (
    "세트|군데|차례|사람|종류|시간|단계|묶음|상자|박스|구간|지점|노선|편성|주일|학기|번째|개월|개년"
    "|개소|사이클|회차|미터|킬로|킬로미터|킬로그램|리터|그램|볼트|와트|퍼센트|프로"
)
_NATIVE_UNIT = (
    f"{_CLEAR}|가지|대|개|명|건|회|번|곳|배|벌|쌍|달|부(?!분)|권|장|매|편|통|분|종|식|량"
    "|팀|주|줄|칸|병|조|해"
)
_SINO_UNIT = (
    f"{_CLEAR}|대|개|명|인|건|회|번|배|차|년|월|일|주|박|분|초|부(?!분)|권|장|매|편|종|식|량|팀|할"
)
# 띄어 썼을 때만 단위로 보는 것까지
_SPACED_UNIT = f"{_NATIVE_UNIT}|{_SINO_UNIT}|역|기|포|톤|원|도|호|층|쪽|지역|현장|기관|업체|분기"
_NATIVE = (
    r"(?:열(?:하나|한|둘|두|셋|세|넷|네|다섯|여섯|일곱|여덟|아홉)"
    r"|(?:스물|서른|마흔|쉰|예순|일흔|여든|아흔)[가-힣]{0,2}?|스무|다섯|여섯|일곱|여덟|아홉|한|두|세|네|열)"
)
_SINO_RUN = rf"[{_DIGIT}{_BIG}](?:\s?[{_DIGIT}{_BIG}])*"

# ── 수처럼 생긴 흔한 낱말 → 뒤에 오면 수로 읽는 말(없으면 늘 낱말) ───────
_BUY = "구입|구매|임차|대여|설치|납품|확보|증설"
_TRIP = "출장|참가|참석|파견|투입|방문|자문|초청|초빙"
_PRINT = "제작|인쇄|제본|복사|출력|배포|발간"
_TERM = "간|일(?![가-힣])|일간|동안|치|임차|대여|출장|체류|소요"
HOMOGRAPHS: dict[str, str] = {
    "세대": _BUY,
    "수대": _BUY,
    **dict.fromkeys(("사명", "오명", "이명", "구명", "수명", "일명"), _TRIP),
    **dict.fromkeys(("사인", "오인", "구인"), f"{_TRIP}|용|승|[일이]조"),
    "사건": "의뢰",
    **dict.fromkeys(("만인", "천인", "백인"), f"{_TRIP}|규모|이상|대상"),
    "사회": "방문|출장",
    "오차": "자문|방문|출장|년도",
    "오일": _TERM,
    "이주": _TERM,
    "사주": _TERM,
    **dict.fromkeys(("세부", "두부", "사부"), _PRINT),
    **dict.fromkeys(("사장", "구장", "천장", "이장"), _PRINT),
    "세분": "자문|초청|초빙",
    **dict.fromkeys(
        (
            "오대산 일대 일부 한인 만회 이번 사번 만차 만일 한일 사일로 이월 만주 "
            "천주 구매 열매 한편 구분 이분 세종 일종 이종 이식 구식 한식 열식 열량 구배 한해 만조 "
            "이차전지"
        ).split(),
        "",
    ),
    **dict.fromkeys(("열차", "세차"), "례"),
    "이차 전지": "",
    # "이" 가 '이것'인 꼴 — "이 구간을 계측"
    **dict.fromkeys(
        (
            f"이 {w}"
            for w in (
                "구간 지점 노선 단계 건 시간 기 역 팀 종류 해 번 차 장 편 현장 지역 기관"
            ).split()
        ),
        "",
    ),
}
_HOMOGRAPH = re.compile(
    _START
    + "(?:"
    + "|".join(
        re.escape(w) + (rf"(?!(?:을|를|의|에|로|이|가)?\s*(?:{after}))" if after else "")
        for w, after in sorted(HOMOGRAPHS.items(), key=lambda kv: -len(kv[0]))
    )
    + ")"
)
# 수가 아니라 '모음'을 뜻하는 관용 표현
_TOGETHER = re.compile(
    rf"{_START}(?:한\s*곳(?:에|에서|으로)|하나로)(?=\s*(?:묶|모[아으이은]|합[치쳐친]|통합|잇|이어|연결|저장"
    r"|보관|관리|정리))"
)

# ── 규칙 ──────────────────────────────────────────────────
_KOREAN = re.compile(
    "|".join(
        (
            # 막연한 수·어림 수
            rf"{_START}몇",
            rf"{_START}수(?:십|백|천|만|억|년|개월|차례)",
            rf"{_START}수(?:회|대|명){_END}",
            rf"{_START}(?:서너|너댓|네댓|네다섯|너더댓|대여섯|예닐곱|일고여덟|여덟아홉|엳아홉|여남은|두세|두서너|한두|두어|두엇|두셋|서넛)",
            rf"{_START}[{_BIG}]+수\s*(?:{_SPACED_UNIT}){_END}",
            # 이웃한 두 수로 적은 어림수 — "오륙 명"·"삼사 회"
            rf"{_START}(?:이삼|삼사|사오|오륙|육칠|칠팔|팔구)\s*(?:{_SPACED_UNIT}){_END}",
            # 날수
            rf"{_START}(?:하루(?!살이)|하룻|이틀|사흘|나흘|닷새|엿새|이레|여드레|아흐레|열흘|보름(?!달)"
            r"|한나절|반나절)",
            # 큰 고유어 수, 홀로 쓴 수, 차례
            rf"{_START}(?:다섯|여섯|일곱|여덟|아홉|스물|스무|서른|마흔|쉰|예순|일흔|여든|아흔)",
            rf"{_START}열(?:하나|한|둘|두|셋|세|넷|네|다섯|여섯|일곱|여덟|아홉)",
            rf"{_START}(?:하나|둘|셋|넷){_END}",
            rf"{_START}(?:첫째|둘째|셋째|넷째|첫\s*번째)",
            rf"{_START}제\s*[{_DIGIT}{_BIG}]+\s*(?:차|단계|호|회|항|조|기|장|절|권|부|편|안|종|급|분기|구간)"
            rf"{_END}",
            rf"{_START}[{_DIGIT}{_BIG}]+차(?:년도|례|시)",
            rf"{_START}[{_DIGIT}]차원",
            # 고유어 수 + 단위. 두·세·네는 뒤에 어떤 낱말이 와도("두 지점"·"세 현장")
            rf"{_START}(?:두|세|네)\s+[가-힣A-Za-z]",
            rf"{_START}{_NATIVE}\s+(?:{_SPACED_UNIT}){_END}",
            rf"{_START}{_NATIVE}(?:{_NATIVE_UNIT}){_END}",
            rf"[가-힣](?:두대|네대|[두세네](?:개|명|건)){_END}",
            rf"{_START}(?:석|넉)\s*(?:달|대|장|점|줄){_END}",
            # 한자어 수 + 단위
            rf"{_START}{_SINO_RUN}\s+(?:{_SPACED_UNIT}){_END}",
            rf"{_START}{_SINO_RUN}(?:{_SINO_UNIT}){_END}",
            rf"{_START}{_SINO_RUN}인(?:용|승|실|조)",
            rf"{_START}{_SINO_RUN}박\s*{_SINO_RUN}일",
            rf"{_START}영\s+(?:대|개|명|건|회|번|원|퍼센트){_END}",
            # 자리 글자가 든 수는 단위가 없어도("이천만 정도"·"천만 규모"·"만여 건")
            rf"{_START}(?=[{_DIGIT}{_BIG}]*[{_BIG}])[{_DIGIT}{_BIG}]{{2,}}{_END}",
            rf"{_START}[{_DIGIT}{_BIG}]*[{_BIG}](?:여(?![가-힣])|여\s*(?:{_SPACED_UNIT}){_END}|\s*단위)",
            # 배수
            rf"{_START}(?:갑절|곱절|과반|반수|반값|반액|반년|반\s*(?:정도|쯤|가량))",
        )
    )
)
_MONEY = re.compile(
    "|".join(
        (
            r"[₩￦$€£¥%‰]",
            rf"[{_BIG}]\s*원(?:대|선|권|어치)?{_END}",
            rf"{_START}[수몇{_DIGIT}{_BIG}조]*조\s*원(?:대|선)?{_END}",
            rf"{_START}[수몇{_DIGIT}{_BIG}]*억(?=\s*(?:원|대|여|단위|규모)|[^가-힣]|$)",
            rf"퍼센트|{_START}(?:달러|유로(?!폼)|엔화|위안화)",
        )
    )
)
_ENGLISH = re.compile(
    r"(?<![A-Za-z])(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|[a-z]+teen"
    r"|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|billions?"
    r"|trillions?|dozens?|pairs?|couple|half|quarter|once|twice|thrice|double|triple|quad|quadruple"
    r"|first|second|third|percent|dollars?|euros?|won|krw|usd)(?![A-Za-z])",
    re.IGNORECASE,
)
_ROMAN = re.compile(r"(?<![A-Za-z])(?:[IVX]{2,}|[ivx]{2,})(?![A-Za-z])")

# ── 글 펴기 ───────────────────────────────────────────────
_FILLERS = str.maketrans("", "", "\u115f\u1160\u3164\uffa0")  # 빈칸으로 보이는 한글 채움 문자
_TAG = re.compile(r"</?[A-Za-z][^<>]*>")
_JOINER = re.compile(r"[-‐-―·•./_,*()\[\]{}'\"“”‘’~|\\+]+")
_JOINERS = re.compile(r"\s*[-‐-―·•./_,*()\[\]{}'\"“”‘’~|\\+]+\s*")


def plain_text(text: str) -> str:
    """HTML 표기(두 겹까지)·전각·풀어 쓴 자모를 펴고 보이지 않는 글자를 지운 한 줄."""
    out = html.unescape(html.unescape(text)).translate(_FILLERS)
    out = unicodedata.normalize("NFKC", out)
    out = "".join(ch for ch in out if unicodedata.category(ch) not in ("Cf", "Mn", "Me"))
    return " ".join(out.split())


def without_idioms(text: str) -> str:
    """ "한곳에 모으는"·"하나로 묶는"처럼 수가 아닌 관용 표현을 가린 글."""
    return _TOGETHER.sub("가", text)


def _is_korean_number(text: str) -> bool:
    masked = without_idioms(text)
    masked = _HOMOGRAPH.sub(lambda m: "가" * len(m.group(0)), masked)
    return bool(korean_numbers(masked) or _KOREAN.search(masked))


def number_kind(text: str) -> str | None:
    """글에 수·금액이 있으면 갈래("digit"|"money"|"korean"), 없으면 None."""
    if any(unicodedata.numeric(ch, None) is not None for ch in text):
        return "digit"  # 원문자·분수처럼 펴면 꼴이 바뀌는 것까지 — 원문에서 본다
    plain = plain_text(text)
    if any(unicodedata.numeric(ch, None) is not None for ch in plain) or _ROMAN.search(plain):
        return "digit"
    untagged = _TAG.sub("", plain)
    joined = (_JOINERS.sub("", untagged), _JOINER.sub("", untagged))
    forms = dict.fromkeys((plain, untagged, *joined))
    if any(_MONEY.search(f) for f in forms):
        return "money"
    if any(_is_korean_number(f) or _ENGLISH.search(f) for f in forms):
        return "korean"
    return None
