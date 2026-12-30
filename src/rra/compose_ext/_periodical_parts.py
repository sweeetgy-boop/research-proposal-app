"""정기 보고서의 바깥 부품 조립 (ADR 0147) — 자료원·글쓰기·표지·인쇄를 한 곳에서 고른다.

함수마다 가짜 모드와 진짜가 있다. 진짜 어댑터를 만들면 그 함수의 끝만 바꾼다. 아직 없는 것은
None 이고 `compose_ext/periodicals.build` 가 꺼진 것으로 친다(그림만은 없어도 기본 표지로
발행할 수 있다).
"""

from __future__ import annotations

from pathlib import Path


def sources(parts, cfg):
    """{설정 sources[].id: PeriodicalSourcePort} — 켠 것만."""
    if parts.fake:
        from rra.adapters.fake.periodicals import FakeDownSource, FakePeriodicalSource

        return {s.id: s for s in (FakePeriodicalSource(), FakeDownSource())}
    from rra.compose_ext._periodical_sources import periodical_sources

    return {s.id: s for s in periodical_sources(parts.settings, cfg)}


def writer(parts, cfg):
    """PeriodicalWriterPort."""
    if parts.fake:
        from rra.adapters.fake.periodicals import FakePeriodicalWriter

        return FakePeriodicalWriter()
    from rra.compose_ext import _periodical_ai

    return _periodical_ai.writer(parts, cfg)


def painter(parts, cfg, covers):
    """CoverPainterPort. None 이면 기본 표지만 쓴다."""
    if parts.fake:
        from rra.adapters.fake.periodicals import FakeCoverPainter

        return FakeCoverPainter(covers["weekly"])
    from rra.compose_ext import _periodical_ai

    return _periodical_ai.painter(parts, cfg)


def printing(parts, cfg):
    """(PeriodicalPagesPort, PeriodicalPrinterPort, PeriodicalHwpxPort)."""
    if parts.fake:
        from rra.adapters.fake.periodicals import (
            FakePeriodicalHwpx,
            FakePeriodicalPages,
            FakePeriodicalPrinter,
        )

        return FakePeriodicalPages(), FakePeriodicalPrinter(), FakePeriodicalHwpx()
    from rra.adapters.printing.chromium import ChromiumPrinter
    from rra.adapters.rendering._periodical_fonts import PeriodicalFonts
    from rra.adapters.rendering.periodical_hwpx import PeriodicalHwpx
    from rra.adapters.rendering.periodical_pages import PeriodicalPages

    folder = Path(parts.settings.config_dir) / "periodicals"
    fonts = PeriodicalFonts(folder / "fonts")
    return PeriodicalPages(fonts, folder / "pages.css"), ChromiumPrinter(), PeriodicalHwpx(fonts)
