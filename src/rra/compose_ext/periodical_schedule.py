"""정기 보고서의 예약을 보이는 화면과 [초안 알림 받기] 조립 (ADR 0147). 정기 보고서가 켜져 있으면
함께 켜진다 — 예약이 꺼져 있어도 "꺼져 있음"을 보인다. 실행은 `_periodical_schedule` 이다."""

from __future__ import annotations

NEEDS_PROJECTS = False


def build(parts):
    from rra.domain.models.periodical_settings import PeriodicalSettings

    cfg = parts.feature_config("periodicals", PeriodicalSettings)
    if not cfg.enabled:
        return None
    from rra.adapters import system
    from rra.application.services.scheduled_drafts import ScheduleBoard
    from rra.compose_ext._periodical_schedule import board_reads, schedule_book

    issues, spent = board_reads(parts.settings, parts.clock)
    return ScheduleBoard(
        schedule_book(parts.settings), cfg, now=system.utc_now, issues=issues, spent=spent
    )
