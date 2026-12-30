"""정기 보고서의 진짜 AI 부품 (ADR 0147) — `_periodical_parts` 가 부른다."""

from __future__ import annotations

from pathlib import Path


def writer(parts, cfg):
    """PeriodicalWriterPort. 외부 AI 만 쓴다 — 로컬 모델 자리는 보지 않는다. 키가 없으면 누를 때마다
    연결되지 않는다고 알린다(지난 호를 보는 화면까지 꺼지지 않게)."""
    from rra.application.usecases.write_periodical import WritePeriodical, WriterVoices
    from rra.composition import build_llm_cost_meter

    named = parts.prompts.named
    return WritePeriodical(
        WriterVoices(
            summary=parts.ask("periodical_summary").argon,
            write=parts.ask("periodical_write").argon,
            choose=parts.ask("periodical_topics").argon,
            summary_prompt=named("periodical_summary"),
            weekly_prompt=named("periodical_weekly"),
            lead_prompt=named("periodical_lead"),
            topics_prompt=named("periodical_topics"),
            plan_prompt=named("periodical_plan"),
        ),
        build_llm_cost_meter(parts.settings),
        cfg,
    )


def painter(parts, cfg):
    """CoverPainterPort 또는 None(키나 설정이 없다)."""
    from rra.composition import build_cover_painter

    folder = Path(parts.settings.config_dir)
    return build_cover_painter(
        parts.settings, [(folder / name).read_bytes() for name in cfg.cover.style_images]
    )
