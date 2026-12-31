"""정기 보고서 예약 실행 조립 (ADR 0147) — launchd 가 부르는 `rra periodicals run-due`. 앱 전체를
조립하지 않는다. 앱이 떠 있지 않아도 돈다."""

from __future__ import annotations

import asyncio


def schedule_book(settings):
    from rra.adapters.periodicals.file_store import FilePeriodicalSchedule
    from rra.adapters.periodicals.memory_store import MemoryPeriodicalSchedule
    from rra.config_loader import feature_data_dir

    if settings.fake_llm:
        return MemoryPeriodicalSchedule()
    return FilePeriodicalSchedule(feature_data_dir(settings, "periodicals"))


def build_desk(settings, notifier=None):
    """앱 밖(명령)에서 쓰는 PeriodicalDesk 또는 None(기능이 꺼져 있다)."""
    from rra.adapters import system
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.compose_ext import WorkspaceParts, periodicals
    from rra.composition import build_prompt_library

    return periodicals.build(
        WorkspaceParts(  # 정기 보고서가 쓰는 것만 — 제안서·과제·자료 저장소는 주지 않는다
            settings=settings,
            fake=bool(settings.fake_llm),
            runs=None,
            projects=None,
            store=None,
            forms={},
            form_renderer=None,
            notifier=notifier,
            prompts=build_prompt_library(settings),
            live_search=None,
            repo=None,
            version={},
            tasks=AsyncioTaskRunner(),
            clock=system.utc_stamp,
            today=system.korea_today,
            new_token=system.new_token,
        )
    )


def build_scheduled_drafts(settings):
    """ScheduledDrafts 또는 None(기능이나 두 예약이 모두 꺼져 있다 — 아무 폴더도 만들지 않는다)."""
    from rra.adapters import system
    from rra.adapters.periodicals.server_work import ServerLocks
    from rra.application.services.scheduled_drafts import ScheduledDrafts
    from rra.composition import build_notifier
    from rra.config_loader import data_path, feature_config, resolve_data_dir
    from rra.domain.models.periodical import ISSUE_KINDS
    from rra.domain.models.periodical_settings import PeriodicalSettings
    from rra.domain.rules.backup_schedule import BackupSettings
    from rra.domain.rules.periodical_schedule import switched_on

    cfg = feature_config(settings, "periodicals", PeriodicalSettings)
    if not any(switched_on(kind, cfg) for kind in ISSUE_KINDS):
        return None
    notifier = build_notifier(settings)
    desk = build_desk(settings, notifier)
    if desk is None:
        return None
    return ScheduledDrafts(
        desk=desk,
        create=desk.open,
        book=schedule_book(settings),
        others=ServerLocks(
            backups=data_path(settings, feature_config(settings, "backup", BackupSettings).folder),
            deploy_lock=resolve_data_dir(settings) / "deploy" / ".lock",
        ),
        notifier=notifier,
        registered=_registered(settings),
        now=system.utc_now,
        clock=system.utc_stamp,
        sleep=asyncio.sleep,
        drain=getattr(notifier, "drain", _nothing),
    )


def _registered(settings):
    """소유자 키가 지금 등록된 사번의 것인가. 가짜 모드의 직원은 정해져 있어 지울 수 없다."""
    if settings.fake_llm:
        return lambda owner: True
    from rra.composition import build_auth_store

    return build_auth_store(settings).is_staff_owner


async def _nothing() -> None:
    """알림이 꺼져 있으면 기다릴 메일이 없다."""
