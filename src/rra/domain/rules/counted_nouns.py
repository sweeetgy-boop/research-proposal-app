"""세는 단위 없이 이름씨에 바로 붙은 수 (ADR 0137) — 순수 함수.

"일곱 역" 을 "세 역" 으로 적으면 단위가 없어 `number_words` 가 읽지 못한다. 단위를 하나씩 더하는
대신 **"수 + 이름씨" 짝이 원문에 있는가**를 본다. 버리지 않고 표시만 한다.
- `number`: 같은 이름씨에 원문은 다른 수를 적었다 — 확실히 다르다
- `counted`: 원문에 그 수는 없지만 그만큼 늘어놓았다("역사, 선로, 차량" → "세 분야")
- `count`: 원문에서 그 수를 찾을 수 없다 — 의심일 뿐이라 견주는 AI 가 지울 수 있다
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from rra.domain.rules import invented_claims as claims
from rra.domain.rules import number_words

_ONES = "하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|한|두|세|네"
_TENS = "열|스물|서른|마흔|쉰|예순|일흔|여든|아흔"
_WORD = re.compile(
    rf"(?<![가-힣\d.,])(?P<n>(?:{_TENS})(?:{_ONES})|스무|서른|마흔|쉰|예순|일흔|여든|아흔|열"
    r"|다섯|여섯|일곱|여덟|아홉|한|두|세|네|[이삼사오육칠팔구]?[십백천][일이삼사오육칠팔구십백]{0,5}"
    r"|\d{1,3}(?:,\d{3})*(?![\d.,]))"
    r"(?P<gap>\s+|(?<=\d))(?:(?:새|주요|큰|작은|다른|서로\s*다른)\s+)?(?P<noun>[가-힣]{1,12})"
)
# 수보다 다른 말일 때가 많은 것 — "점검을 한 역", "열 손실", "이틀을 쉰 뒤", "이천 시민",
# 붙여 쓴 "0.35였다"·"3구간".
# 원문이 같은 이름씨에 다른 수를 적었을 때만 본다
_DOUBTFUL = frozenset("한 열 쉰 이천 사천 백 천 십".split())
_DID = re.compile(r"(?:[을를만도로]|마다|못|안|처음|함께|같이|대로)\s*\Z")  # "점검을 한 역"
_NOT_NOUN = re.compile(
    r"(?:뒤|후|전|때|등|및|중|가운데|이상|이하|미만|초과|모두|다|더|채)(?![가-힣])"
)
_SAME_KIND = ("개", "곳", "명", "대", "")  # 이름씨를 세는 단위 — "막힘 3건" 의 3은 역의 수가 아니다
_COUNTER = re.compile(r"(?:의)?\s+(?:(?:새|주요|큰|작은)\s+)?(?P<noun>[가-힣]{1,12})")
_BEFORE = re.compile(r"(?P<noun>[가-힣]{1,12})\s+(?:(?:모두|약|총|각각|전체|단)\s+)?\Z")
_SENTENCE = re.compile(r"(?<=[^\d\s][.!?])\s+")
_ITEM = r"[가-힣A-Za-z0-9]+(?:\s[가-힣A-Za-z0-9]+){0,2}?"
_LIST = re.compile(
    rf"{_ITEM}(?:\s*[,·ㆍ]\s*{_ITEM}|(?:와|과|이?랑)\s{_ITEM}|\s(?:및|또는)\s{_ITEM})+"
)
_BETWEEN = re.compile(r"\s*[,·ㆍ]\s*|(?<=[가-힣])(?:와|과|이?랑)\s|\s(?:및|또는)\s")


@dataclass(frozen=True)
class Counted:
    n: Fraction
    noun: str  # 조사를 뗀 말
    shown: str
    start: int
    doubtful: bool = False


_COPULA = re.compile(r"(?:이다|이었다|였다|이며|이고|이었고|였고|이었으나|였으나)\Z")
_PARTICLE = tuple("가은는이도로만의에와과을를")


def _same(a: str, b: str) -> bool:
    """같은 이름씨인가. "창가에"·"창가 가운데" 처럼 조사로 보이는 끝 글자 하나는 봐준다."""
    short, long = sorted((a, b), key=len)
    return a == b or (len(long) - len(short) == 1 and long == short + long[-1:]
                      and long.endswith(_PARTICLE))  # fmt: skip


@lru_cache(maxsize=4096)
def _noun(token: str) -> str:
    return claims.stem(_COPULA.sub("", token) or token)


def _value(word: str) -> Fraction | None:
    found = number_words.measures(f"{word} 개")
    return found[0].raw if found else None


@lru_cache(maxsize=1024)
def bare(text: str) -> tuple[Counted, ...]:
    """단위 없이 센 것 — "세 역"·"3 항목". 단위로 읽힌 수("세 곳")는 뺀다."""
    taken = [(m.start, m.end) for m in number_words.measures(text) if m.unit]
    out = []
    for m in _WORD.finditer(text):
        if any(a <= m.start("n") < b for a, b in taken) or _NOT_NOUN.match(m["noun"]):
            continue
        n = _value(m["n"])
        if n is None or (m["n"] == "한" and _DID.search(text[: m.start()])):
            continue
        out.append(
            Counted(n, _noun(m["noun"]), m[0], m.start(), not m["gap"] or m["n"] in _DOUBTFUL)
        )
    return tuple(out)


@lru_cache(maxsize=1024)
def _pairs(sentence: str) -> frozenset[tuple[Fraction, str]]:
    """원문의 한 문장에서 이름씨와 바로 이어진 수 — "세 역"·"3개 역"·"역 3곳"."""
    out = {(c.n, c.noun) for c in bare(sentence)}
    for m in number_words.measures(sentence):
        if m.unit not in _SAME_KIND:
            continue
        if after := _COUNTER.match(sentence, m.end):
            out.add((m.raw, _noun(after["noun"])))
        if before := _BEFORE.search(sentence[: m.start]):
            out.add((m.raw, _noun(before["noun"])))
    return frozenset(out)


def _numbers(sentence: str) -> set[Fraction]:
    return {m.raw for m in number_words.measures(sentence) if m.unit in _SAME_KIND}


def _lists(text: str) -> set[int]:
    return {len(_BETWEEN.split(m[0])) for m in _LIST.finditer(text)}


def _kinds(noun: str, text: str) -> int:
    """ "새 방식"·"기존 방식" — 그 이름씨를 꾸민 말이 몇 가지인가."""
    return len(set(re.findall(rf"([가-힣A-Za-z0-9]+)\s+(?:[가-힣]+)?{re.escape(noun)}", text)))


def odd(sentence: str, allowed: Sequence[str]) -> tuple[str, str, str] | None:
    """(갈래, 쓴 말, 원문의 말). 원문에 있는 짝이면 없다."""
    mine = bare(sentence)
    if not mine:
        return None
    parts = [s for t in allowed for s in _SENTENCE.split(t) if s.strip()]
    pairs = {p: s for s in parts for p in _pairs(s)}
    weak: tuple[str, str, str] | None = None
    for c in mine:
        if any(n == c.n and _same(noun, c.noun) for n, noun in pairs):
            continue
        near = [s for s in parts if c.noun in s]
        if any(c.n in _numbers(s) for s in near):  # "11개 역 가운데 3곳" 을 "세 역" 으로
            continue
        other = next((s for (_, noun), s in pairs.items() if _same(noun, c.noun)), None)
        if other is not None:
            return "number", c.shown, other
        if c.doubtful or weak is not None or c.n in _lists(sentence[c.start :]):
            continue
        text = " ".join(allowed)
        told = c.n in _lists(text) or c.n == _kinds(c.noun, text)
        weak = ("counted" if told else "count", c.shown, near[0] if near else "")
    return weak
