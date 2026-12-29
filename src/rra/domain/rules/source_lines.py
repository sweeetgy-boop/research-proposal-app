"""줄이 바뀐 자리를 잇는 규칙 (ADR 0135) — PDF 에는 줄 끝이 낱말 끝인지 가운데인지 적혀 있지 않다.

"1,234," / "567건" 을 빈칸으로 이으면 수가 달라진다. 확실하지 않은 이음은 알린다(`Joint.guess`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rra.domain.rules import source_text

_TAIL = re.compile(r"(?<![\d.,])(\d[\d,]*)([.,])$")
_TAIL_ANY = re.compile(r"\d[.,]$")
_GROUPS = re.compile(r"^\d{1,3}(?:,\d{3})*$")
_YEAR = re.compile(r"^(?:19|20)\d\d$")
_DATE_PART = re.compile(r"^\d{1,2}\s*[.．](?:\s|$)")
_SIGN_END = re.compile(r"(?:^|[\s(~±])[-−–±]$")
_WORD_HYPHEN = re.compile(r"\w[-‐–]$")
_NO_SPACE_BEFORE = frozenset("%‰℃°.,;:)]}〉》」』】〕")
_NO_SPACE_AFTER = frozenset("([{〈《「『【〔")


@dataclass(frozen=True)
class Joint:
    glue: str
    guess: bool = False  # 수가 걸려 있는데 확실하지 않다


def joint(a: str, b: str, *, flowing: bool) -> Joint:
    """줄 a 의 끝과 줄 b 의 앞 사이. `flowing` 은 줄 끝의 빈칸을 남기는 파일인가 — 그렇다면 빈칸
    없이 끝난 줄은 낱말 가운데다."""
    if not a or not b or a[-1].isspace() or b[0].isspace():
        return Joint(" ")
    x, y = a[-1], b[0]
    if y.isdigit():
        if m := _TAIL.search(a):
            return _number(m.group(1), m.group(2), b, flowing)
        if x.isdigit():
            return Joint("") if flowing else Joint(" ", guess=True)
        if _SIGN_END.search(a):
            return Joint("")
    if x in _NO_SPACE_AFTER or (y in _NO_SPACE_BEFORE and x.isalnum()):
        return Joint("")
    if x == "\xad" or (_WORD_HYPHEN.search(a) and y.isalnum()):
        return Joint("")  # "infra-" / "structure" — 줄 때문에 넣은 붙임표인지 몰라 남겨 둔다
    if flowing and x.isalnum() and y.isalnum():
        return Joint("")
    return Joint(" ")


def _number(head: str, mark: str, b: str, flowing: bool) -> Joint:
    if mark == ",":
        whole = bool(_GROUPS.match(head)) and re.match(r"\d{3}(?!\d)", b) is not None
        return Joint("" if whole else " ", guess=not (whole and flowing))
    if _YEAR.match(head) or _DATE_PART.match(b):
        return Joint(" ")  # "2024." / "5. 3."
    return Joint("", guess=not flowing)


def splits_number(a: str, b: str) -> bool:
    """줄이 바뀌며 수 하나가 갈라졌는가 — 그렇다면 여기서 문단이 끝난 것이 아니다."""
    a, b = a.rstrip(), b.lstrip()
    if not _TAIL_ANY.search(a) or not b[:1].isdigit():
        return False
    if source_text.numbering(b) is not None or source_text.list_marker(b) is not None:
        return False
    return joint(a, b, flowing=False).glue == ""
