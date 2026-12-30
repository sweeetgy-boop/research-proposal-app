"""정기 보고서의 색 — 글과 바탕의 대비 (ADR 0147). WCAG 의 셈법, 순수 함수."""

from __future__ import annotations

from collections.abc import Sequence

from rra.domain.models.periodical_settings import Palette

SMALL, LARGE = 4.5, 3.0  # 작은 글 / 큰 글(24px 넘는 굵은 숫자)과 도형
_LIGHT = ("paper", "box")
_PAIRS: tuple[tuple[str, Sequence[str], float], ...] = (
    ("ink", _LIGHT, SMALL),
    ("body", _LIGHT, SMALL),
    ("muted", _LIGHT, SMALL),
    ("accent_text", _LIGHT, SMALL),
    ("second_text", _LIGHT, SMALL),
    ("accent", _LIGHT, LARGE),
    ("second", _LIGHT, LARGE),
    ("on_dark", ("dark",), SMALL),
    ("dark_accent", ("dark",), SMALL),
)


def _light(color: str) -> float:
    parts = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((_light(a), _light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def weak_pairs(palette: Palette) -> list[tuple[str, str, float]]:
    """대비가 모자란 (글, 바탕, 대비). 비어야 쓸 수 있는 묶음이다."""
    return [
        (text, ground, round(found, 2))
        for text, grounds, least in _PAIRS
        for ground in grounds
        if (found := contrast(getattr(palette, text), getattr(palette, ground))) < least
    ]


def palette_of(palettes: Sequence[Palette], *wanted: str) -> Palette:
    """원하는 차례대로 있는 첫 묶음. 없으면 설정의 첫 묶음."""
    by_id = {p.id: p for p in palettes}
    return next((by_id[w] for w in wanted if w in by_id), palettes[0])
