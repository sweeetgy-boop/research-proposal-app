"""주간 사진 점검 조립 (ADR 0144) — `_backup.py` 처럼 앱이 뜰 때 도는 일이다."""

from __future__ import annotations

import asyncio


def _settings(settings):
    """꺼져 있거나 가짜 모드면 None."""
    from rra.config_loader import feature_config
    from rra.domain.rules.photo_audit import PhotoAuditSettings

    cfg = feature_config(settings, "photo_audit", PhotoAuditSettings)
    return cfg if cfg.enabled and not settings.fake_llm else None


def _state(settings):
    from rra.adapters.backup import FilePhotoAuditState
    from rra.config_loader import feature_data_dir

    return FilePhotoAuditState(feature_data_dir(settings, "photo_audit") / "state.json")


def build_photo_audit(settings, *, notifier, store):
    """점검은 읽기만 한다 — 사진 저장소가 아니라 폴더 경로만 준다. store 는 제안서 저장소."""
    from rra.adapters import system
    from rra.adapters.backup import PhotoAuditReader
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.application.services.photo_audit_watch import PhotoAuditWatch
    from rra.application.usecases.generating import SomethingGenerating
    from rra.application.usecases.photos_in_use import PhotosUsedByProposals
    from rra.composition import active_report_jobs
    from rra.config_loader import data_location, data_path, feature_config
    from rra.domain.rules.backup_schedule import BackupSettings

    cfg = _settings(settings)
    if cfg is None:
        return None
    backup = feature_config(settings, "backup", BackupSettings)
    # 자동 백업이 꺼져 있으면 백업 폴더를 보지 않는다 — 스위치 하나로 함께 켜진다 (ADR 0154)
    backups = data_path(settings, backup.folder) if backup.enabled else None
    return PhotoAuditWatch(
        PhotoAuditReader(data_location(settings, "photos"), backups, chunk=cfg.chunk_kb << 10),
        _state(settings),
        notifier,
        cfg,
        used=PhotosUsedByProposals(store),
        busy=SomethingGenerating(store, reports=lambda: active_report_jobs(settings)),
        tasks=AsyncioTaskRunner(),
        sleep=asyncio.sleep,
        now=system.local_now,
    )


def build_photo_check_line(settings):
    """관리자 화면의 "사진 점검" 한 줄을 내는 함수. 꺼져 있으면 None."""
    from rra.config_loader import feature_config
    from rra.domain.rules.backup_schedule import BackupSettings
    from rra.domain.rules.photo_audit import status_text

    if _settings(settings) is None:
        return None
    state = _state(settings)
    backed_up = feature_config(settings, "backup", BackupSettings).enabled
    return lambda: status_text(state.load(), backed_up=backed_up)
