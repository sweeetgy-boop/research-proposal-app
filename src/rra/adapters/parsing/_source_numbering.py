"""문서 프로그램이 자동으로 매기는 번호를 글로 — HWPX·HWP·DOCX 가 함께 쓴다 (ADR 0135).

"제 1 장" 이나 "1.1" 이 자동 번호면 파일의 글에는 번호가 없다. 번호 모양(틀)과 문단 순서로 화면에
보이는 번호를 다시 센다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_ROMAN = ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))
_SYLLABLES = "가나다라마바사아자차카타파하"
_JAMO = "ㄱㄴㄷㄹㅁㅂㅅㅇㅈㅊㅋㅌㅍㅎ"
_KOREAN = "일이삼사오육칠팔구"
_HANJA = "一二三四五六七八九"


def _roman(n: int) -> str:
    out = ""
    for value, sign in _ROMAN:
        while n >= value:
            out, n = out + sign, n - value
    return out


def _tens(n: int, digits: str, ten: str) -> str:
    if n > 99:
        return str(n)
    high, low = divmod(n, 10)
    return (
        (digits[high - 1] if high > 1 else "")
        + (ten if high else "")
        + (digits[low - 1] if low else "")
    )


def number(n: int, style: str) -> str:
    """style: digit·circled·roman·roman_small·latin·latin_small·syllable·jamo·korean·hanja·none."""
    if style == "none" or n < 1:
        return ""
    if style == "circled" and n <= 20:
        return chr(0x2460 + n - 1)
    if style in ("roman", "roman_small") and n < 40:
        return _roman(n) if style == "roman" else _roman(n).lower()
    if style in ("latin", "latin_small") and n <= 26:
        return chr((65 if style == "latin" else 97) + n - 1)
    if style in ("syllable", "jamo") and n <= 14:
        return (_SYLLABLES if style == "syllable" else _JAMO)[n - 1]
    if style == "korean":
        return _tens(n, _KOREAN, "십")
    if style == "hanja":
        return _tens(n, _HANJA, "十")
    return str(n)


@dataclass
class Level:
    text: str = ""  # 번호 틀 — "제 %1 장"·"%1.%2"
    style: str = "digit"
    start: int = 1


@dataclass
class Numbering:
    levels: dict[int, Level] = field(default_factory=dict)  # 0부터
    bullet: str = ""  # 글머리표면 그 기호
    counts: dict[int, int] = field(default_factory=dict)

    def next(self, level: int) -> str:
        """이 단계의 다음 번호 글. 틀이 없으면 빈칸."""
        if self.bullet:
            return self.bullet
        shape = self.levels.get(level)
        if shape is None:
            return ""
        self.counts[level] = self.counts.get(level, shape.start - 1) + 1
        for deeper in [k for k in self.counts if k > level]:
            del self.counts[deeper]

        def value(at: int) -> str:
            here = self.levels.get(at) or Level()
            return number(self.counts.get(at, here.start), here.style)

        return re.sub(r"%(\d)", lambda m: value(int(m.group(1)) - 1), shape.text).strip()


def bullet(char: str) -> str:
    """글머리표 — 기호 글꼴의 사용자 정의 글자는 무슨 기호인지 알 수 없어 • 로."""
    char = char.strip()
    return "•" if not char or "\ue000" <= char[0] <= "\uf8ff" else char
