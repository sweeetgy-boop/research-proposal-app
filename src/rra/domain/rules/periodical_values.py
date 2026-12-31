"""자료의 수 가운데 '값'이 되는 것 (ADR 0147) — 큰 숫자와 도해에 크게 찍을 수 있는 수. 순수 함수.

도면 부호("제어부(200)")·식 번호·출원번호는 수가 아니고, 연도·날짜·차례("5단계")와 단위 없는 수는
글에는 쓰되 값으로 크게 찍지 않는다.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

from rra.domain.models.periodical_diagram import Measure

_SIGN = r"\d{1,4}[a-e]?"
_MARKS = re.compile(
    rf"(?<=[가-힣A-Za-z])\s?\((?!(?:19|20)\d\d\)){_SIGN}(?:\s*,\s+{_SIGN}|,{_SIGN}(?!\d))*\)"
    r"|\[\d{1,4}\]|【\d+】"  # 참고문헌 [12], 특허 문단 【0012】
    r"|\b\d{2}-\d{4}-\d{5,7}(?:호|\b)"  # 출원·등록번호
    r"|(?<![가-힣])(?:수학식|화학식|식|그림|표|도|청구항)\s*\(?\d{1,3}\)?(?![\d.,]*\d|\s?[%°a-zA-Z개년월일])"
    r"|\b(?:Eq|Eqs|Fig|Figs|Table|Equation|Figure|Ref)\.?\s*\(?\d{1,3}\)?(?!\d)"
)
# 연도·날짜·차례 — 양이 아니다. 기간은 "년간"·"개월"·"일간" 으로 적힌다
_NOT_AMOUNTS = frozenset(
    "년 년도 월 일 시 분기 차 차년도 년차 호 호선 번 번째 회차 단계 등급 조 항 쪽 층 D d".split()
)
_WORD = re.compile(r"[A-Za-z]{4,}")  # "417 villages" — 우리말로 옮겨 글에 쓴다
_ONE_OF = frozenset("개 건 곳 명 대 가지 종 회 번 사람 인".split())


def plain(text: str) -> str:
    """부호와 번호를 뺀 글 — 여기에서 수를 뽑고, AI 에게도 이것을 보인다."""
    return _MARKS.sub("", text)


def showable(m: Measure) -> bool:
    """크게 찍을 수 있는 값인가."""
    unit = m.unit.strip()
    if not unit or unit in _NOT_AMOUNTS or _WORD.fullmatch(unit):
        return False
    if not any(c.isdigit() for c in m.value):
        return False
    return not (m.value == "1" and unit in _ONE_OF)  # "1개" 는 알려 주는 것이 없다


# ── 막대로 견줄 수 있는 크기 ─────────────────────────────
# 쉼표는 세 자리마다일 때만 — "1,5" 를 15 로 읽지 않는다
_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_TERM = re.compile(rf"({_NUMBER})\s?([십백천]?)([만억조]?)\s*")
_TIMES = {"": 1, "십": 10, "백": 100, "천": 1000, "만": 10**4, "억": 10**8, "조": 10**12}
_LOOSE = re.compile(
    r"이상|이하|미만|초과|최대|최소|안팎|내외|가량|정도|^약|^여(?=\s|[명건개곳]$)|[~∼～±]"
)


def amount(m: Measure) -> tuple[float, str] | None:
    """(크기, 바탕 단위) — "3.4만"·"2조 5,000억", 단위 칸의 "만㎡"·"억원" 까지 읽는다. 범위·음수·
    "약"·"이상" 처럼 한 수로 볼 수 없는 값은 None."""
    value, said = m.value.strip(), f"{m.value.strip()} {m.unit.strip()}"
    total = part = 0.0  # part: 아직 만·억·조를 만나지 않은 자리("3천5백만" 의 3천5백)
    at, large, small = 0, float("inf"), float("inf")
    while term := _TERM.match(said, at):
        if _TIMES[term[2]] >= small:  # "3 500" 은 한 수가 아니다
            return None
        small = _TIMES[term[2]]
        part += float(term[1].replace(",", "")) * small
        if term[3]:
            if _TIMES[term[3]] >= large:  # "5억 3조"
                return None
            large, small = _TIMES[term[3]], float("inf")
            total, part = total + part * large, 0.0
        at = term.end()
    unit = said[at:].strip()
    if not at or at < len(value) or _LOOSE.search(unit):
        return None
    return total + part, unit


# ── 일본 자료의 수와 보도자료의 줄인 연도를 우리말 꼴로 ──────
# 영문 날짜·단위는 `periodical_numbers.canonical` 이 읽는다. 뜻이 꼭 같은 것만 바꾼다
_SHORT_MONTH = re.compile(
    r"['’‘`´](\d\d)\s?[.년]\s?(\d{1,2})(?:\s?월|(?![\d가-힣]))"
)  # ’33.10월, ’17.2
_SHORT_YEAR = re.compile(r"['’‘`´](\d\d)(?:\s?년|(?=\s?[~∼～]))")
_KANA = re.compile("[ぁ-んァ-ヶ一-龥]")
_ERA = {"令和": 2018, "平成": 1988, "昭和": 1925}
_ERA_YEAR = re.compile(rf"({'|'.join(_ERA)})\s?(\d{{1,2}}|元)\s?(年度?)")
_JP = (("ヶ月", "개월"), ("か月", "개월"), ("カ月", "개월"), ("年間", "년간"), ("年度", "년도"),
       ("時間", "시간"), ("分間", "분간"), ("億", "억"), ("兆", "조"), ("万", "만"), ("千", "천"),
       ("年", "년"), ("月", "월"), ("日", "일"), ("分", "분"), ("円", "엔"), ("人", "명"),
       ("名", "명"), ("件", "건"), ("回", "회"), ("駅", "개 역"), ("両", "량"))  # fmt: skip
_JP_AFTER = re.compile(rf"(?<=[\d억조만천])\s?({'|'.join(k for k, _ in _JP)})")


def in_korean(text: str) -> str:
    """ "令和3年2月5日" → "2021년2월5일", "7万人" → "7만명", "’33.10월" → "2033년 10월"."""
    text = _SHORT_MONTH.sub(lambda m: f"20{m[1]}년 {int(m[2])}월", text)
    text = _SHORT_YEAR.sub(r"20\1년", text)
    if not _KANA.search(text):
        return text
    out = unicodedata.normalize("NFKC", text).replace("平均", "평균 ")
    out = _ERA_YEAR.sub(lambda m: f"{_ERA[m[1]] + (1 if m[2] == '元' else int(m[2]))}{m[3]}", out)
    names = dict(_JP)
    while (done := _JP_AFTER.sub(lambda m: names[m[1]], out)) != out:  # "7万人" 은 두 번
        out = done
    return out


# 뒤에 글자가 이어지면 단위가 아니다 ("3 members")
_APART = re.compile(
    r"(?<=\d) +(?=(?:%p?|％|℃|°C|㎞|㎡|㎜|km/h|km|mm|cm|m/s|m|kg|kWh|MWh|GWh|kW|MW|GW|kV|kHz|MHz"
    r"|GHz|Hz|dB|kN|MPa|ms)(?![A-Za-z²³]))"
)


_ONE_SIGN = str.maketrans({"㎞": "km", "㎜": "mm", "㎝": "cm", "㎏": "kg", "％": "%"})


def one_sign(text: str) -> str:
    return text.translate(_ONE_SIGN)


def tight_units(text: str) -> str:
    """기호로 적는 단위는 수에 붙이고 한 꼴로 — "3.7 %" 와 "3.7%", "㎞" 와 "km" 가 한 호에 섞이지
    않게."""
    return _APART.sub("", one_sign(text))


_RAIL = r"(?:Metropolitan |Urban |City )?(?:Metro|Subway|Railway|Rapid Transit|Urban Railway)"


def in_home_names(text: str, names: Mapping[str, str]) -> str:
    """영어 자료의 국내 노선을 우리말로 — "Seoul Subway Line 9" → "서울 지하철 9호선". 노선 번호가
    있는 것만 바꾼다("Seoul Metro" 는 회사 이름일 수 있다)."""
    for name, ours in names.items():
        no = r"Line\s(?:No\.?\s?)?(\d{1,2})(?![\d.])"
        text = re.sub(
            rf"\b{re.escape(name)}\s(?:{_RAIL}\s)?(?:System\s)?{no}", rf"{ours} \1호선", text
        )
        text = re.sub(
            rf"\b{no}\s(?:of|in|on)\s(?:the\s)?{re.escape(name)}(?:\s{_RAIL})?\b",
            rf"{ours} \1호선",
            text,
        )
    return text
