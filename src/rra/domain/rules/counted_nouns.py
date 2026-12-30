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
_TAKES = re.compile(r"[을를이가은는]\s*\Z")  # "감지기를 6개" — 앞의 이름씨를 센 수다
# 이름씨가 아닌 앞말 — "재니 9대가"·"멈춘 7대"·"않는 것이 22개". 무엇의 수인지 거기서는 모른다
_NO_NOUN = re.compile(
    r"(?:[니면고서여아어한된던는춘린난든진친쓴단운른])\Z|\A(?:것|이|그|결과|평균|곳|수)[이은을의]?\Z"
)
_ALONE = re.compile(
    r"(?<![가-힣])(하나|둘|셋|넷|다섯|여섯|일곱|여덟|아홉|열)(?=(?:이|은|을|만|에|의|뿐|도|과)(?![가-힣]))"
)
_SHORT = {"하나": "한", "둘": "두", "셋": "세", "넷": "네"}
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
# 이름씨 뒤가 조사로 시작하면 그 뒤에 무엇이 이어지든 같은 이름씨다("구간에서만큼은")
_TAIL = re.compile(
    r"(?:에|은|는|이|가|을|를|의|와|과|로|으로|도|만|마다|까지|부터|뿐|별|씩|조차|밖에|보다|처럼|라|커녕"
    r"|대로|들|였|입니|당|마저|쯤|정도|하고|며|고|란|든|간)"
)
# 첫 글자만 같은 다른 낱말 — "회의"·"회로"
_OTHER_WORDS = frozenset(
    "회의 회로 사이 사과 차로 가로 기도 문의 도로 대로 수도 지도 창가 길이".split()
)


@lru_cache(maxsize=4096)
def _same(a: str, b: str) -> bool:
    """같은 이름씨인가 — 같은 앞머리 뒤에 남는 것이 양쪽 다 없거나 조사로 시작한다."""
    if a == b:
        return True
    most = next(
        (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b))
    )
    for size in range(most, 0, -1):
        if size == 1 and (a[:2] in _OTHER_WORDS or b[:2] in _OTHER_WORDS):
            return False
        if all(not t or _TAIL.match(t) for t in (a[size:], b[size:])):
            return True
    return False


@lru_cache(maxsize=4096)
def _noun(token: str) -> str:
    """이다 꼴만 뗀 말 — 조사는 `_same` 이 본다."""
    return _COPULA.sub("", token) or token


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


@lru_cache(maxsize=1024)
def _free(sentence: str) -> frozenset[Fraction]:
    """어느 이름씨를 셌는지 바로 옆에 적히지 않은 수 — "11개 역 가운데 3곳". "장비 6대를 3개 구간에"
    의 6은 장비의 수이고 3은 구간의 수라서 여기 들지 않는다."""
    out = {_value(_SHORT.get(m[1], m[1])) for m in _ALONE.finditer(sentence)}
    for m in number_words.measures(sentence):
        if m.unit not in _SAME_KIND or not m.unit:
            continue
        after = _COUNTER.match(sentence, m.end)
        if after and not _NOT_NOUN.match(after["noun"]) and not after["noun"].endswith("다"):
            continue
        before = _BEFORE.search(sentence[: m.start])
        if before and not (_NOT_NOUN.match(before["noun"]) or _NO_NOUN.search(before["noun"])):
            if m.unit != "곳" or not _TAIL.match(before["noun"][-1]):
                if not _TAIL.match(before["noun"][-1]) or _TAKES.search(before["noun"]):
                    continue
        out.add(m.raw)
    return frozenset(n for n in out if n is not None)


@lru_cache(maxsize=1024)
def _told(sentence: str) -> tuple[Counted, ...]:
    """단위를 붙여 센 것 — "6개 구간"·"구간 6곳"."""
    out = []
    for m in number_words.measures(sentence):
        if m.unit not in _SAME_KIND or not m.unit:
            continue
        after = _COUNTER.match(sentence, m.end)
        before = _BEFORE.search(sentence[: m.start])
        if after and not _NOT_NOUN.match(after["noun"]) and sentence[m.end] == " ":
            out.append(Counted(m.raw, _noun(after["noun"]), m.shown, m.start, True))
        elif before and not _NOT_NOUN.match(before["noun"]):
            out.append(Counted(m.raw, _noun(before["noun"]), m.shown, m.start, True))
    return tuple(out)


def _lists(text: str) -> set[int]:
    return {len(_BETWEEN.split(m[0])) for m in _LIST.finditer(text)}


def _kinds(noun: str, text: str) -> int:
    """ "새 방식"·"기존 방식" — 그 이름씨를 꾸민 말이 몇 가지인가."""
    return len(set(re.findall(rf"([가-힣A-Za-z0-9]+)\s+(?:[가-힣]+)?{re.escape(noun)}", text)))


_HANGUL = re.compile(r"[가-힣]+")


def odd(sentence: str, allowed: Sequence[str]) -> tuple[str, str, str] | None:
    """(갈래, 쓴 말, 원문의 말). 원문에 있는 짝이면 없다."""
    mine = (*bare(sentence), *_told(sentence))
    if not mine:
        return None
    parts = [s for t in allowed for s in _SENTENCE.split(t) if s.strip()]
    pairs = {p: s for s in parts for p in _pairs(s)}
    weak: tuple[str, str, str] | None = None
    for c in mine:
        if any(n == c.n and _same(noun, c.noun) for n, noun in pairs):
            continue
        near = [s for s in parts if any(_same(w, c.noun) for w in _HANGUL.findall(s))]
        # "전철기 180대를 … 멈춘 7대는" — 받아 말하는 다음 문장까지
        after = [b for a, b in zip(parts, parts[1:], strict=False) if a in near]
        if any(c.n in _free(s) for s in (*near, *after)):  # "11개 역 가운데 3곳" 을 "세 역" 으로
            continue
        other = next((s for (_, noun), s in pairs.items() if _same(noun, c.noun)), None)
        if other is not None:
            return "number", c.shown, other
        if c.doubtful or weak is not None or c.n in _lists(sentence[c.start :]):
            continue
        text = " ".join(allowed)
        told = c.n in _lists(text) or c.n == _kinds(claims.stem(c.noun), text)
        weak = ("counted" if told else "count", c.shown, near[0] if near else "")
    return weak
