"""주간·월간 정기 보고서 조립 (ADR 0147). 스위치는 `config/periodicals.yaml enabled`, 월간은
`monthly.enabled` 도 켜야 한다. 저장은 `data/periodicals/`(가짜 모드는 메모리)."""

from __future__ import annotations

import logging
from pathlib import Path

NEEDS_PROJECTS = False  # 과제와 무관하다 — 부서의 간행물이다

logger = logging.getLogger("rra.periodical")


def build(parts, *, store=None, printing=None):
    """`store`·`printing` 은 시험 도구만 준다 — 가짜 모드도 파일에 남기거나 진짜로 찍을 때."""
    from rra.domain.models.periodical_settings import PeriodicalSettings

    cfg = parts.feature_config("periodicals", PeriodicalSettings)
    if not cfg.enabled:
        return None
    from rra.adapters import system
    from rra.application.services.periodical_desk import PeriodicalDesk
    from rra.application.services.periodical_records import PeriodicalRecords
    from rra.compose_ext import _periodical_parts as outer

    folder = Path(parts.settings.config_dir)
    covers = {
        "weekly": (folder / cfg.weekly.default_image).read_bytes(),
        "monthly": (folder / cfg.monthly.default_image).read_bytes(),
    }
    writer = outer.writer(parts, cfg)
    if writer is None:
        logger.warning("periodicals.not_ready part=writer")
        return None
    pages, printer, hwpx = printing or outer.printing(parts, cfg)
    store, sources = store or _store(parts), outer.sources(parts, cfg)
    return PeriodicalDesk(
        settings=cfg,
        store=store,
        sources=sources,
        writer=writer,
        painter=outer.painter(parts, cfg, covers),
        pages=pages,
        printer=printer,
        hwpx=hwpx,
        default_covers=covers,
        runner=parts.tasks,
        clock=parts.clock,
        today=system.korea_today,  # 기간이 끝났는지는 한국 날짜로 본다
        new_token=parts.new_token,
        records=PeriodicalRecords(_records(store), parts.clock),
        comparer=outer.comparer(parts, cfg),
        studies=outer.studies(parts, cfg, store, sources, writer),
        implied=outer.implied(parts, cfg, store, writer),
    )


def _records(store):
    """비용과 AI 가 쓴 글의 기록 — 호의 파일과 같은 자리에 둔다."""
    from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore
    from rra.adapters.periodicals.records import FilePeriodicalRecords, MemoryPeriodicalRecords

    if isinstance(store, MemoryPeriodicalStore):
        return MemoryPeriodicalRecords()
    return FilePeriodicalRecords(store.root)


def _store(parts):
    if parts.fake:
        from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore

        return MemoryPeriodicalStore()
    from rra.adapters.periodicals.file_store import FilePeriodicalStore

    return FilePeriodicalStore(parts.data_dir("periodicals"))
