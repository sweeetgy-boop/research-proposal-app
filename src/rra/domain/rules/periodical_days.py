"""자료가 앞일로 적은 날이 이 호의 기간 안인가 — "24일 고시한다" (ADR 0147). 순수 함수.

그 일을 정말 했는지는 자료로 알 수 없다. 글을 고치지 않고, 담당자가 다시 보게 알린다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date

from rra.domain.models.periodical import NewsItem, Period

_DID = "고시|공고|시행|개최|개통|착공|준공|공포|발표|공개|체결|출범|배포|실시|시작|운행|마감"
_SPAN = (  # "7일 이내에", "7일 뒤" 는 날짜가 아니다
    r"(?!간|마다|\s?(?:동안|이내|이상|안에|만에|전에|전까지|뒤(?![가-힣])|뒤에|후(?![가-힣])|후에))"
)
_TOLD = r"(?!\s?(?:이같이|이 같이|이렇게|이처럼|이와 같이))"  # 말한 날이다
_AHEAD = re.compile(
    r"(?:(?<![\d.])(\d{4})\.\s?(\d{1,2})\.\s?(\d{1,2})\.(?!\d)"
    r"|(?:(?<!\d)(?:(\d{4})년\s?)?(\d{1,2})월\s?)?(?<!\d)(\d{1,2})일"
    rf"{_SPAN}{_TOLD})"
    r"(?:(?!\d일|밝히[고며]|밝힌|밝혔|말하[고며]|\d{4}\.)[^.\n]){0,60}?"
    rf"(?:(?:{_DID})(?:(?:한|된|에 들어간)다|합니다|됩니다|에 들어갑니다|(?:할|될) (?:예정|계획"
    r"|방침)|하기로)|[을를] (?:연다|엽니다))"
)


_DONE = re.compile(rf"(?:{_DID})(?:[·‧,]\s?(?:{_DID}))*(?:했|됐|되었|하였)")
_NAMED = re.compile(_DID)
_TOLD_AFTER = re.compile(r"고\s|며|는|던")  # "시행한다고 밝혔다"


def _day(m: re.Match[str], told: date) -> date | None:
    year, month, day = (int(x) if x else 0 for x in (m[1] or m[4], m[2] or m[5], m[3] or m[6]))
    said, month = month, month or told.month
    try:
        found = date(year or told.year, month, day)
        if year or found >= told:
            return found
        if said:  # "1월 3일" 을 12월에 말했으면 이듬해다
            return found.replace(year=told.year + 1) if (told - found).days > 180 else found
        late = told.month == 12  # 달이 없고 이미 지난 날이면 다음 달이다
        return date(told.year + late, 1 if late else told.month + 1, day)
    except ValueError:
        return None


def mistimed(text: str, source: str, told: date | None, end: date) -> bool:
    """자료가 앞일로만 적은 일("9일 고시한다")을 "고시했다" 로 쓰거나, 이미 지난 날의 일을 자료의
    말 그대로 "고시한다" 로 썼는가."""
    ahead = {w for m in _AHEAD.finditer(source) for w in _NAMED.findall(m[0][-12:])}
    did = {w for m in _DONE.finditer(source) for w in _NAMED.findall(m[0])}
    if any(w in ahead - did for m in _DONE.finditer(text) for w in _NAMED.findall(m[0])):
        return True
    return any(
        told is not None
        and m[0].endswith("다")
        and not _TOLD_AFTER.match(text, m.end())
        and (day := _day(m, told)) is not None
        and day <= end
        for m in _AHEAD.finditer(text)
    )


def due(
    items: Iterable[NewsItem], read: Mapping[str, str], period: Period
) -> list[tuple[str, str]]:
    """[(소식 제목, 자료의 구절)] — 문장마다."""
    out = []
    for item in items:
        told = item.published.value
        if told is None or item.published.precision != "day":
            continue
        for m in _AHEAD.finditer(read.get(item.id, "") or item.summary):
            day = _day(m, told)
            if day and told <= day and period.start <= day <= period.end:
                out.append((item.title, " ".join(m[0].split())))
    return list(dict.fromkeys(out))
