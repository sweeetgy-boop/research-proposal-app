"""앞으로의 일을 끝난 일처럼 쓴 글 (ADR 0150) — 자료는 "고시할 예정"인데 "고시했다". 순수 함수.

자료의 글은 저장하지 않으므로, 읽을 때 하기로 한 일과 이미 한 일의 낱말("고시")만 소식에 적어 둔다.
낱말이 없는 옛 소식은 요약에서 찾되 막지 않고 알리기만 한다(`maybe`). 글이 단 출처 가운데
하나라도 그 일을 했다고 하면 걸지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from rra.domain.models.periodical import NewsItem

MOST = 60
_NOUN = r"([가-힣]{2,10})"
_AHEAD = (
    re.compile(
        rf"{_NOUN}(?:할|될|하게 될)\s*"
        r"(?:예정|계획|방침|전망|것으로\s?(?:보|전망|예상|예측|기대))"
    ),
    re.compile(rf"{_NOUN}(?:하기로|되기로)\s?(?:했|한|하|결정|합의)"),
    re.compile(rf"{_NOUN}하겠다"),
    re.compile(rf"{_NOUN}(?<![할될])\s예정(?![가-힣]*\s?(?:지|부지|구간))"),
    re.compile(
        rf"{_NOUN}(?<![할될])(?:을|를)?\s(?:계획이다|계획이라|방침이다|방침이라|앞두고|앞둔)"
    ),
)
# "고시했다"·"고시됐다"·"고시된 계획". "고시한 뒤 시행할 예정" 의 고시는 아직 하지 않은 일이다
_PAST = re.compile(
    rf"{_NOUN}(?:(?:했|하였|됐|되었)(?!으면|다면|을 때)"
    r"|(?:한|된)(?=\s)(?!\s(?:뒤|후|다음|이후|경우|때))"
    r"|(?:을|를)?\s?(?:완료(?!할|될|하기로|\s?예정|\s?계획)|마쳤|마친\s|마치고|마무리했|끝냈))"
)
# 말하는 일과 두루 쓰는 말은 어느 일을 가리키는지 알 수 없다
_VAGUE = {"발표", "설명", "추진", "진행", "계획", "예정", "강조", "제시"}


def _words(patterns: Iterable[re.Pattern[str]], text: str) -> list[str]:
    found = (re.sub("[을를]$", "", m[1]) for p in patterns for m in p.finditer(text))
    return [w for w in dict.fromkeys(found) if len(w) > 1 and w not in _VAGUE][:MOST]


def ahead_in(text: str) -> list[str]:
    """하기로 한 일."""
    return _words(_AHEAD, text)


def done_in(text: str) -> list[str]:
    """이미 한 일."""
    return _words((_PAST,), text)


def _same(a: str, b: str) -> bool:
    return a.endswith(b) or b.endswith(a)


def slips(text: str, items: Iterable[NewsItem], maybe: bool = False) -> list[str]:
    """끝난 일처럼 적었는데 단 출처는 모두 앞으로의 일이라고 한 것."""
    said = done_in(text)
    if not said:
        return []
    ahead: list[str] = []
    done: list[str] = []
    for i in items:
        ahead += [*i.ahead, *ahead_in(i.title)]
        if maybe and not (i.ahead or i.done):
            ahead += ahead_in(i.summary)
        done += [*i.done, *done_in(i.title)]
    return [
        w for w in said if any(_same(w, a) for a in ahead) and not any(_same(w, d) for d in done)
    ]
