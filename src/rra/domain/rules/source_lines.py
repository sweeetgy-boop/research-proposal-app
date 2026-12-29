"""줄이 바뀐 자리를 잇는 규칙 (ADR 0135) — PDF 에는 줄 끝이 낱말 끝인지 가운데인지 적혀 있지 않다.

"1,234," / "567건" 을 빈칸으로 이으면 수가 달라진다. 확실하지 않은 이음은 알린다(`Joint.guess`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rra.domain.rules import source_text

_COMMA = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})*),$")
_POINT = re.compile(r"(?<![\d.,])(\d[\d,]*)\.$")
_YEAR = re.compile(r"^(?:19|20)\d\d$")
_PERCENT = re.compile(r"^\d+[%‰℃°]")  # 수 바로 뒤의 단위 — "5개" 는 새 문장일 수 있어 넣지 않는다
_NUMBER_END = re.compile(r"\d[.,]?$")
_SIGN_END = re.compile(r"(?:^|[\s(~±])[-−–±]$")
_BETWEEN = re.compile(r"\d\s*[-−–]$")  # "3 -" — 음수의 부호가 아니라 범위·빼기다
_WORD_HYPHEN = re.compile(r"\w[-‐–]$")
_NO_SPACE_BEFORE = frozenset("%‰℃°.,;:)]}〉》」』】〕")
_NO_SPACE_AFTER = frozenset("([{〈《「『【〔")


# 글 사이에 있던 것의 자리 (한글·워드). 파일의 글에는 없는 글자다
SEEN = "\x1e"  # 보이는 것이 있었다 — 그림·도형·글상자
GONE = "\x1f"  # 보이지 않는 것이 있었다 — 지운 글·숨긴 글·각주 표시
_DIGIT_BEFORE = re.compile(r"[\d.,\-−–±]")
_DIGITS_AFTER = re.compile(r"[.,]?\d")
_GAP = re.compile(r"[ \x1e\x1f]+")


@dataclass(frozen=True)
class Joint:
    glue: str
    guess: bool = False  # 수가 걸려 있는데 확실하지 않다


def settle(text: str) -> tuple[str, int]:
    """글 사이에 있던 것의 자리를 글로 — (글, 이어진 수인지 확실하지 않은 곳의 수).

    보이는 것이 있던 자리는 늘 빈칸이다. 보이지 않는 것의 자리는 낱말을 가르지 않게 붙이되, 양쪽이
    수면 한 수인지 두 수인지 알 수 없으므로 빈칸을 두고 알린다."""
    doubts = 0

    def fill(m: re.Match[str]) -> str:
        nonlocal doubts
        if SEEN not in m[0] and GONE not in m[0]:
            return m[0]
        if SEEN in m[0] or " " in m[0]:
            return " "
        before = m.start() > 0 and _DIGIT_BEFORE.match(text, m.start() - 1)
        if before and _DIGITS_AFTER.match(text, m.end()):
            doubts += 1
            return " "
        return ""

    return (_GAP.sub(fill, text), doubts) if SEEN in text or GONE in text else (text, 0)


def joint(a: str, b: str, *, flowing: bool) -> Joint:
    """줄 a 의 끝과 줄 b 의 앞 사이. `flowing` 은 줄 끝의 빈칸을 남기는 파일인가 — 그렇다면 빈칸
    없이 끝난 줄은 낱말 가운데다. 수가 걸린 자리는 `flowing` 이어도 늘 알린다: 문단의 마지막 줄도
    빈칸 없이 끝난다."""
    if not a or not b or a[-1].isspace() or b[0].isspace():
        return Joint(" ")
    x, y = a[-1], b[0]
    if y.isdigit() or (y in ".," and b[1:2].isdigit()):
        if _NUMBER_END.search(a):
            return Joint("" if _one_number(a, b) else " ", guess=True)
        if _SIGN_END.search(a):
            return Joint(" " if _BETWEEN.search(a) else "", guess=True)
        if x in "-−–":
            return Joint("", guess=True)  # "2023-" / "12"
    if x in _NO_SPACE_AFTER or (y in _NO_SPACE_BEFORE and x.isalnum()):
        return Joint("")
    if x == "\xad" or (_WORD_HYPHEN.search(a) and y.isalnum()):
        return Joint("")  # "infra-" / "structure" — 줄 때문에 넣은 붙임표인지 몰라 남겨 둔다
    if flowing and x.isalnum() and y.isalnum():
        return Joint("")
    return Joint(" ")


def _one_number(a: str, b: str) -> bool:
    """줄이 바뀌며 갈라진 수 하나가 확실한가. 헷갈리면 아니다 — 없던 수를 만드느니 갈라 둔다."""
    if not b[0].isdigit():
        return a[-1].isdigit()  # "3" / ".2" — 점·쉼표로 시작하는 줄은 없다
    if _COMMA.search(a):
        return re.match(r"\d{3}(?!\d)", b) is not None
    point = _POINT.search(a)
    return point is not None and not _YEAR.match(point[1]) and _PERCENT.match(b) is not None


def splits_number(a: str, b: str) -> bool:
    """줄이 바뀌며 수 하나가 갈라졌는가 — 그렇다면 여기서 문단이 끝난 것이 아니다."""
    a, b = a.rstrip(), b.lstrip()
    if not a or not b or source_text.numbering(b) or source_text.list_marker(b):
        return False
    return _NUMBER_END.search(a) is not None and joint(a, b, flowing=False) == Joint("", True)


def doubtful(a: str, b: str) -> bool:
    """두 줄을 나누어 두지만 한 수였을 수도 있는가. "…19" / "92. 다음" 은 목록으로 보여도 모른다."""
    return joint(a.rstrip(), b.lstrip(), flowing=False).guess
