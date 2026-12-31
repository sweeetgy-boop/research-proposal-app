"""월간 마지막 쪽의 출처 줄 (ADR 0147) — 글자를 줄이지 않고 긴 제목을 견본처럼 줄여 적는다.

한 건은 두 줄까지. 쪽에 다 들지 않으면 외국어 제목부터, 그다음 긴 것부터 한 줄로 줄인다 —
"읽기 전에" 가 늘 보이게. 매체와 날짜는 남기고, 링크와 한글 파일에는 온 제목이 있다.
크기는 `pages.css` 의 변수에서 읽는다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.adapters.rendering._periodical_fonts import PeriodicalFonts

_VAR = re.compile(r"--((?:source|reading|list|roomy|tight|close)-[a-z-]+):\s*([\d.]+)px")
_HANGUL = re.compile("[가-힣]")
MOST = 2  # 한 건의 줄
_FORM = ("head", "size", "line", "pad", "rest", "note-size", "note-wide", "note-line")
# 글자 크기는 tight 와 close 가 같다 — close 는 줄 사이만 좁다
_FORMS = {"roomy": "roomy", "tight": "tight", "close": "tight close"}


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

    def _high(self, form: str, texts: Sequence[str], notes: str) -> float:
        """분야마다 한 쪽인 호의 출처 쪽 — 제목 아래에서 이 글들이 차지하는 높이."""
        px = {k: self._px[f"{form}-{k}"] for k in _FORM}
        rows = sum(self._count(t, px["size"], self._px["list-wide"]) for t in texts)
        high = px["head"] + rows * px["line"] + len(texts) * (2 * px["pad"] + 1) + 1
        if notes:
            high += px["rest"]
            high += self._count(notes, px["note-size"], px["note-wide"]) * px["note-line"]
        return high

    def split(self, texts: Sequence[str], notes: str) -> tuple[str, list[int]]:
        """(모양, 쪽마다의 건수). 견본처럼 몇 건이면 넉넉하게(roomy), 많으면 촘촘하게(tight), 그래도
        넘치면 줄 사이를 좁혀(close) 한 쪽에 적는다. 다 넘칠 때만 두 쪽으로 나누고 안내는 뒤쪽에
        둔다. 제목은 줄이지 않는다."""
        room = self._px["list-room"]
        for form, name in _FORMS.items():
            if self._high(form, texts, notes) <= room:
                return name, [len(texts)]
        for form in ("roomy", "tight"):
            first = len(texts) - 1
            while first > 1 and self._high(form, texts[:first], "") > room:
                first -= 1
            if self._high(form, texts[first:], notes) <= room:
                break
        return form, [first, len(texts) - first]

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
