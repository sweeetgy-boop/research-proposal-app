"""정기 보고서의 바깥 부품 조립 (ADR 0147) — 자료원·글쓰기·표지·인쇄를 한 곳에서 고른다.

함수마다 가짜 모드와 진짜가 있다. 진짜 어댑터를 만들면 그 함수의 끝만 바꾼다. 아직 없는 것은
None 이고 `compose_ext/periodicals.build` 가 꺼진 것으로 친다(그림만은 없어도 기본 표지로
발행할 수 있다).
"""

from __future__ import annotations

from dataclasses import replace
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


def studies(parts, cfg, store, sources, writer):
    """StudyBoard — 연구 칸의 후보와 글 (ADR 0152). 그 모양을 쓰지 않으면 None."""
    if not (cfg.field_pages.enabled and cfg.field_pages.research):
        return None
    from rra.application.services.periodical_studies import StudyBoard

    if parts.fake:
        from rra.adapters.fake.periodical_studies import FakeStudyEditor

        editor = FakeStudyEditor(cfg)
    else:
        from rra.compose_ext import _periodical_ai
        from rra.compose_ext._periodical_sources import study_sources

        editor = _periodical_ai.studies(
            parts, cfg, study_sources(parts.settings, cfg, sources), writer
        )
    return StudyBoard(store=store, editor=editor, settings=cfg, clock=parts.clock)


def implied(parts, cfg, store, writer):
    """ImpliedBoard — 월간의 시사점 후보 (ADR 0152). 그 모양을 쓰지 않으면 None."""
    if not (cfg.field_pages.enabled and cfg.field_pages.research):
        return None
    from rra.application.services.periodical_implied import ImpliedBoard

    if parts.fake:
        from rra.adapters.fake.periodical_studies import FakeImplier

        maker = FakeImplier(cfg)
    else:
        from rra.compose_ext import _periodical_ai

        maker = _periodical_ai.implied(parts, cfg, writer)
    return ImpliedBoard(store=store, implier=maker, clock=parts.clock)


def comparer(parts, cfg):
    """PeriodicalComparer — 쓴 글을 자료와 견준다. 꺼져 있으면 None."""
    if not cfg.compare.enabled:
        return None
    from rra.application.services.periodical_compare import PeriodicalComparer

    if parts.fake:
        from rra.adapters.fake.periodicals import FakePeriodicalCompare, FakePeriodicalRewrite

        return PeriodicalComparer(FakePeriodicalCompare(), FakePeriodicalRewrite(), None, cfg)
    from rra.application.usecases.compare_sentences import CompareSentences
    from rra.application.usecases.rewrite_periodical_texts import RewritePeriodicalTexts
    from rra.domain.models.final_report_settings import CompareSettings
    from rra.domain.rules import periodical_compare as rules

    def outside(stage):  # 로컬 모델은 대신하지 않는다 — 답이 없으면 사람이 확인한다
        return replace(parts.ask(stage), local=None)

    named = parts.prompts.named
    return PeriodicalComparer(
        CompareSentences(
            outside("periodical_compare"),
            named("periodical_compare"),
            CompareSettings(
                batch_chars=cfg.compare.batch_chars,
                batch_sentences=cfg.compare.batch_sentences,
                max_calls_per_chapter=cfg.compare.max_calls,
            ),
            read=rules.read,
            look_for=rules.LOOK_FOR,
        ),
        RewritePeriodicalTexts(
            outside("periodical_rewrite"), named("periodical_rewrite"), cfg.text.sentence_chars
        ),
        cost_meter(parts),
        cfg,
    )


def cost_meter(parts):
    """LLMCostMeterPort — 견주기와 다시 쓰기에 든 돈."""
    from rra.composition import build_llm_cost_meter

    return build_llm_cost_meter(parts.settings)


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
