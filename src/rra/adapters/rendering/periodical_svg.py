"""도해의 배치(`rules/periodical_drawing`) → SVG 글과 PNG (ADR 0147). 글은 모두 XML 에 쓸 수 없는
글자를 지우고 이스케이프한다."""

from __future__ import annotations

import tempfile
from collections.abc import Mapping
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr  # nosec B406 — 만들기만 한다

from rra.adapters.figures.png import svg_to_png
from rra.adapters.rendering._periodical_fonts import FILES, SANS, SERIF, PeriodicalFonts
from rra.adapters.rendering._report_xml import clean
from rra.application.ports.periodical_print import PrintFailed
from rra.domain.rules.periodical_drawing import Box, Drawing, Head, Ink, Stroke, Words

PNG_WIDTH = 2080  # 한글 파일에 넣는 그림 — 본문 폭 160mm 에서 330dpi
MAX_PNG_BYTES = 2_000_000


def to_svg(
    drawing: Drawing, inks: Mapping[Ink, str], label: str = "", *, ground: bool = False
) -> str:
    """`inks` 는 배치가 쓰는 색 이름 → `#RRGGBB`. `ground` 면 바탕도 칠한다."""
    body = f'<rect width="100%" height="100%" fill="{inks["ground"]}"/>' if ground else ""
    body += "".join(_shape(s, inks) for s in drawing.shapes)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {drawing.width:g} '
        f'{drawing.height:g}" width="{drawing.width:g}" height="{drawing.height:g}" role="img" '
        f"aria-label={quoteattr(clean(label))}>{body}</svg>"
    )


def _shape(s: Words | Box | Stroke | Head, inks: Mapping[Ink, str]) -> str:
    ink = inks[s.ink]
    if isinstance(s, Words):
        return words(s, ink)
    if isinstance(s, Box):
        look = f'fill="none" stroke="{ink}" stroke-width="2"' if s.outline else f'fill="{ink}"'
        return (
            f'<rect x="{s.x:g}" y="{s.y:g}" width="{s.width:g}" height="{s.height:g}" '
            f'rx="{s.radius:g}" {look}/>'
        )
    if isinstance(s, Head):
        return f'<path d="{s.path}" fill="{ink}"/>'
    return (
        f'<path d="{s.path}" fill="none" stroke="{ink}" stroke-width="{s.width:g}" '
        f'opacity="{s.opacity:g}"/>'
    )


def words(s: Words, color: str, spacing: float = 0) -> str:
    family = SERIF if s.serif else SANS
    tight = f' letter-spacing="{spacing:g}"' if spacing else ""
    return (
        f'<text x="{s.x:g}" y="{s.y:g}" font-family="{family}" font-size="{s.size:g}" '
        f'font-weight="{s.weight}" text-anchor="{s.anchor}"{tight} fill="{color}">'
        f"{escape(clean(s.text))}</text>"
    )


def to_png(drawing: Drawing, inks: Mapping[Ink, str], fonts: PeriodicalFonts) -> bytes:
    """한글 파일에 넣을 그림."""
    chars = "".join(s.text for s in drawing.shapes if isinstance(s, Words))
    svg = to_svg(drawing, inks, ground=True)
    return rasterize(svg, chars, fonts, zoom=PNG_WIDTH / drawing.width, max_bytes=MAX_PNG_BYTES)


def rasterize(svg: str, chars: str, fonts: PeriodicalFonts, *, zoom: float,
              max_bytes: int) -> bytes:  # fmt: skip
    """SVG → PNG. 묶어 둔 글꼴만 쓴다. `chars` 는 그림에 나오는 글자."""
    needed = "".join(sorted({*chars, " "}))
    with tempfile.TemporaryDirectory(prefix="rra-periodical-") as folder:
        files = []
        for (family, weight), name in FILES.items():
            path = Path(folder) / name.removesuffix(".gz")
            path.write_bytes(fonts.cut(family, weight, needed))
            files.append(path)
        try:
            return svg_to_png(svg, font_files=files, zoom=zoom, max_bytes=max_bytes)
        except ValueError:
            raise PrintFailed("한글 파일에 넣을 그림을 만들지 못했습니다.") from None
