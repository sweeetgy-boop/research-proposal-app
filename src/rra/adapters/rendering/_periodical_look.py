"""색 묶음을 쪽(CSS)과 도해가 쓰는 이름으로 (ADR 0147). 색은 설정에서만 온다."""

from __future__ import annotations

from rra.domain.models.periodical import Strip
from rra.domain.models.periodical_settings import Palette
from rra.domain.rules.periodical_drawing import Ink

_COLORS = ("paper", "box", "dark", "ink", "body", "muted", "accent", "accent_text", "second",
           "second_text", "line", "soft", "on_dark", "dark_accent")  # fmt: skip


def css(palette: Palette, strip: Strip) -> str:
    colors = "".join(f"--{k.replace('_', '-')}:{getattr(palette, k)};" for k in _COLORS)
    return f":root{{{colors}--strip:{strip.x:.1%} {strip.y:.1%}}}"


def inks(palette: Palette, *, dark: bool = False) -> dict[Ink, str]:
    """도해의 색. `dark` 는 어두운 상자 안."""
    p = palette
    if dark:
        plain: tuple[Ink, ...] = ("ink", "body", "muted", "line", "soft", "second", "second_text")
        return {
            **dict.fromkeys(plain, p.on_dark),
            "accent": p.dark_accent, "accent_text": p.dark_accent, "ground": p.dark,
        }  # fmt: skip
    return {
        "ink": p.ink, "body": p.body, "muted": p.muted, "line": p.line, "soft": p.soft,
        "accent": p.accent, "accent_text": p.accent_text, "second": p.second,
        "second_text": p.second_text, "ground": p.box,
    }  # fmt: skip
