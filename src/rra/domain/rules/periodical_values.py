"""자료의 수 가운데 '값'이 되는 것 (ADR 0147) — 큰 숫자와 도해에 크게 찍을 수 있는 수. 순수 함수.

도면 부호("제어부(200)")·식 번호·출원번호는 수가 아니고, 연도·날짜·차례("3단계")와 단위 없는 수는
글에는 쓰되 값으로 크게 찍지 않는다.
"""

from __future__ import annotations

import re
import unicodedata

from rra.domain.models.periodical_diagram import Measure

_SIGN = r"\d{1,4}[a-e]?"
_MARKS = re.compile(
    rf"(?<=[가-힣A-Za-z])\s?\((?!(?:19|20)\d\d\)){_SIGN}(?:\s*,\s+{_SIGN}|,{_SIGN}(?!\d))*\)"
    r"|\[\d{1,4}\]|【\d+】"  # 참고문헌 [12], 특허 문단 【0012】
    r"|\b\d{2}-\d{4}-\d{5,7}(?:호|\b)"  # 출원·등록번호
    r"|(?<![가-힣])(?:수학식|화학식|식|그림|표|도|청구항)\s*\(?\d{1,3}\)?(?![\d.,]*\d|\s?[%°a-zA-Z개년월일])"
    r"|\b(?:Eq|Eqs|Fig|Figs|Table|Equation|Figure|Ref)\.?\s*\(?\d{1,3}\)?(?!\d)"
)
_COUNTERS = "본|공구|필지|세대|가구|그루|척|기"
_COUNTED = re.compile(rf"\s?({_COUNTERS})(?=[^가-힣]|[을를이가은는의과와에로만도까]|$)")
_BARE = re.compile(r"\d[\d,.]*")
# 연도·날짜·차례 — 양이 아니다. 기간은 "년간"·"개월"·"일간" 으로 적힌다
_NOT_AMOUNTS = frozenset(
    "년 년도 월 일 시 분기 차 차년도 년차 호 호선 번 번째 회차 단계 등급 조 항 쪽 층 D d".split()
)
_ONE_OF = frozenset("개 건 곳 명 대 가지 종 회 번 사람 인".split())


def plain(text: str) -> str:
    """부호와 번호를 뺀 글 — 여기에서 수를 뽑고, AI 에게도 이것을 보인다."""
    return _MARKS.sub("", text)


def counted(text: str, shown: str, end: int) -> str:
    """ "80" 뒤의 세는 말을 붙인다 — "80본". 이미 단위가 있으면 그대로."""
    m = _COUNTED.match(text, end) if _BARE.fullmatch(shown) else None
    return f"{shown}{m[1]}" if m else shown


def showable(m: Measure) -> bool:
    """크게 찍을 수 있는 값인가."""
    unit = m.unit.strip()
    if not unit or unit in _NOT_AMOUNTS or not any(c.isdigit() for c in m.value):
        return False
    return not (m.value == "1" and unit in _ONE_OF)  # "1개" 는 알려 주는 것이 없다


# ── 외국 자료의 날짜·기간을 우리말 꼴로 ─────────────────────
# 우리말로 옮긴 문장을 자료와 견주려면 자료의 수도 우리말 꼴이어야 한다. 뜻이 꼭 같은 것만 바꾼다
_SHORT_MONTH = re.compile(r"['’‘](\d\d)\s?[.년]\s?(\d{1,2})\s?월")  # 보도자료의 ’27.7월
_SHORT_YEAR = re.compile(r"['’‘](\d\d)\s?년")
_HANGUL = re.compile("[가-힣]")
_MONTHS = {
    m: n
    for n, names in enumerate(
        "jan january|feb february|mar march|apr april|may|jun june|jul july|aug august|"
        "sep sept september|oct october|nov november|dec december".split("|"),
        1,
    )
    for m in names.split()
}
# 첫 글자가 대문자일 때만 — "may 3" 은 달이 아니다
_MONTH = "|".join(m.capitalize() for m in sorted(_MONTHS, key=len, reverse=True))
_MDY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b")
_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\.?(?:,?\s+(\d{{4}}))?\b")
_MY = re.compile(rf"\b({_MONTH})\.?,?\s+(\d{{4}})\b")
_WORDS = {w: n for n, w in enumerate(
    "one two three four five six seven eight nine ten eleven twelve".split(), 1)}  # fmt: skip
_WORD = re.compile(rf"\b({'|'.join(_WORDS)})\b(?=[\s-]+[a-z])", re.I)
_UNITS = {
    "years?": "년", "yrs?": "년", "months?": "개월", "weeks?": "주", "days?": "일",
    "hours?": "시간", "hrs?": "시간", "minutes?": "분", "mins?": "분", "seconds?": "초",
    "percent": "%", "per cent": "%", "percentage points?": "%p", "tonnes?": "톤",
    "stages?": "단계", "phases?": "단계", "times": "회", "people": "명", "persons?": "명",
    "passengers?": "명", "workers?": "명", "participants?": "명", "experts?": "명",
    "metres?": "m", "meters?": "m", "kilomet(?:re|er)s?": "km",
}  # fmt: skip
_UNIT = [(re.compile(rf"(?<=\d)[\s-]{{0,2}}{k}\b", re.I), v) for k, v in _UNITS.items()]
_ERA = {"令和": 2018, "平成": 1988, "昭和": 1925}
_ERA_YEAR = re.compile(rf"({'|'.join(_ERA)})\s?(\d{{1,2}}|元)\s?(年度?)")
_JP = (("ヶ月", "개월"), ("か月", "개월"), ("カ月", "개월"), ("年間", "년간"), ("年度", "년도"),
       ("時間", "시간"), ("分間", "분간"), ("億", "억"), ("兆", "조"), ("万", "만"), ("千", "천"),
       ("年", "년"), ("月", "월"), ("日", "일"), ("分", "분"), ("円", "엔"), ("人", "명"),
       ("名", "명"), ("件", "건"), ("回", "회"), ("駅", "개 역"), ("両", "량"))  # fmt: skip
_JP_AFTER = re.compile(rf"(?<=[\d억조만천])\s?({'|'.join(k for k, _ in _JP)})")


def is_foreign(text: str) -> bool:
    """우리말이 거의 없는 글."""
    return len(_HANGUL.findall(text)) * 20 < len(text)


def in_korean(text: str) -> str:
    """외국 글의 날짜·기간·세는 말을 그 자리에서 우리말 꼴로 — "January 12, 2027" → "2027년 1월
    12일", "15 years" → "15년", "令和8年" → "2026년". 조건 말("at least")은 그대로 둔다.
    우리말 글은 ’27년만 2027년으로 쓴다."""
    text = _SHORT_MONTH.sub(lambda m: f"20{m[1]}년 {int(m[2])}월", text)
    text = _SHORT_YEAR.sub(r"20\1년", text)
    if not text or not is_foreign(text):
        return text

    def day(year: str | None, month: str, number: str) -> str:
        said = f"{_MONTHS[month.lower()]}월"
        return f"{year}년 " * bool(year) + said + f" {number}일" * bool(number)

    out = unicodedata.normalize("NFKC", text)
    out = _MDY.sub(lambda m: day(m[3], m[1], m[2]), out)
    out = _DMY.sub(lambda m: day(m[3], m[2], m[1]), out)
    out = _MY.sub(lambda m: day(m[2], m[1], ""), out)
    out = _WORD.sub(lambda m: str(_WORDS[m[1].lower()]), out)
    for pattern, said in _UNIT:
        out = pattern.sub(said, out)
    out = out.replace("平均", "평균 ")
    out = _ERA_YEAR.sub(lambda m: f"{_ERA[m[1]] + (1 if m[2] == '元' else int(m[2]))}{m[3]}", out)
    names = dict(_JP)
    while (done := _JP_AFTER.sub(lambda m: names[m[1]], out)) != out:  # "10万人" 은 두 번
        out = done
    return out
