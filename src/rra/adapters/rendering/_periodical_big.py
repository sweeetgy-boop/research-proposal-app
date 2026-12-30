"""큰 숫자의 글자 크기 (ADR 0147) — 견본의 크기, 칸보다 넓으면 한 단계 작게. 그 아래로는 줄이지 않고
넘침으로 알린다. 크기와 칸의 폭은 `config/periodicals/pages.css` 의 변수 한 곳에만 적는다.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from rra.adapters.rendering._periodical_fonts import PeriodicalFonts

_VAR = re.compile(r"--([a-z-]+):\s*(-?[\d.]+)px")
_AIR = 2  # 재는 값과 찍히는 값의 차이만큼


class BigNumbers:
    def __init__(self, fonts: PeriodicalFonts, css: str):
        self._fonts = fonts
        self._px = {name: float(size) for name, size in _VAR.findall(css)}

    def less(self, place: str, shown: Sequence[tuple[str, str]]) -> bool:
        """한 단계 작은 크기로 찍을까. `place` 는 week·month·fact, `shown` 은 그 자리의 (숫자, 단위)
        모두 — 나란한 숫자는 크기가 같다."""
        return any(self._wide(place, value, unit) for value, unit in shown)

    def _wide(self, place: str, value: str, unit: str) -> bool:
        px = self._px
        size, gap = px[f"{place}-big"], px[f"{place}-big-gap"]
        wide = self._fonts.width(value, size, 900, serif=True) + gap * len(value)
        weight = 900 if place == "fact" else 700
        wide += self._fonts.width(unit, px[f"{place}-unit"], weight) + px["unit-gap"]
        return wide > px[f"{place}-room"] - _AIR
