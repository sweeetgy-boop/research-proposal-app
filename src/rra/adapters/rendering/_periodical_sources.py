"""월간 마지막 쪽의 출처 줄 (ADR 0147) — 글자를 줄이지 않고 긴 제목을 견본처럼 줄여 적는다.

한 건은 두 줄까지. 쪽에 다 들지 않으면 외국어 제목부터, 그다음 긴 것부터 한 줄로 줄인다 —
"읽기 전에" 가 늘 보이게. 매체와 날짜는 남기고, 링크와 한글 파일에는 온 제목이 있다.
크기는 `pages.css` 의 변수에서 읽는다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.adapters.rendering._periodical_fonts import PeriodicalFonts

_VAR = re.compile(r"--(source-[a-z-]+|reading-[a-z-]+):\s*([\d.]+)px")
_HANGUL = re.compile("[가-힣]")
MOST = 2  # 한 건의 줄


class SourceLines:
    def __init__(self, fonts: PeriodicalFonts, css: str):
        self._fonts = fonts
        self._px = {name: float(size) for name, size in _VAR.findall(css)}

    def _count(self, text: str, size: float, wide: float) -> int:
        """낱말마다 줄을 바꿀 때의 줄 수. 한 낱말이 칸보다 길면 그 안에서 바뀐다."""
        space, lines, at = self._fonts.width(" ", size, 400), 1, 0.0
        for word in text.split():
            need = self._fonts.width(word, size, 400)
            if at and at + space + need > wide:
                lines, at = lines + 1, 0.0
            at += need + (space if at else 0)
            while at > wide:
                lines, at = lines + 1, at - wide
        return lines

    def _lines(self, text: str) -> int:
        return self._count(text, self._px["source-size"], self._px["source-wide"])

    def _within(self, text: str, most: int) -> str:
        """`most` 줄까지 — 끝의 날짜는 남기고 그 앞의 낱말을 뒤에서부터 뺀다."""
        if self._lines(text) <= most:
            return text
        head, _, day = text.rpartition(", ")
        words = head.split()
        while len(words) > 1:
            words.pop()
            short = f"{' '.join(words).rstrip(',.:;')}…, {day}"
            if self._lines(short) <= most:
                return short
        return text

    def fitted(self, texts: Sequence[str], notes: str) -> list[str]:
        px = self._px
        out = [self._within(t, MOST) for t in texts]
        ending = self._count(notes, px["reading-size"], px["reading-wide"]) * px["reading-line"]
        room = px["source-room"] - px["reading-rest"] - ending - len(out) * px["source-least"]
        most = int(room // px["source-line"])
        long = [n for n, t in enumerate(out) if self._lines(t) > 1]
        long.sort(key=lambda n: (bool(_HANGUL.search(texts[n])), -len(texts[n])))
        while long and sum(map(self._lines, out)) > most:
            at = long.pop(0)
            out[at] = self._within(out[at].replace("…", ""), 1)
        return out
