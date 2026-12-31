"""빠진 정기 백업 따라잡기 조립 (ADR 0129) — 기능 확장이 아니라 앱이 뜰 때 도는 일이다."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path


def build_backup_watch(settings, *, notifier):
    """빠진 정기 백업 따라잡기 (ADR 0129) — `config/backup.yaml enabled: false`(지금 값, ADR 0154)
    이거나 가짜 모드면 None. 백업은 정기 백업과 같은 명령(`rra db backup`)을 따로 띄운 프로세스로
    한다 — 앱의 DB 잠금과 이벤트 루프를 붙잡지 않고, 오래 걸리면 끊을 수 있다."""
    from rra.adapters import system
    from rra.adapters.backup import BackupFiles, BackupFolder, CommandBackup, FileWatchState
    from rra.adapters.runs import AsyncioTaskRunner
    from rra.application.services.backup_watch import BackupWatch
    from rra.config_loader import (
        data_location,
        data_path,
        feature_config,
        feature_data_dir,
        resolve_data_dir,
    )
    from rra.domain.rules.backup_schedule import BackupSettings

    cfg = feature_config(settings, "backup", BackupSettings)
    if settings.fake_llm or not cfg.enabled:
        return None
    folder = data_path(settings, cfg.folder)
    db = data_location(settings, "db")
    command = [sys.executable, "-m", "rra.entrypoints.cli", "db", "backup", "--skip-if-busy"]
    env = {  # 이 앱이 보고 있는 자료를 그대로 — 상대 경로가 다르게 풀리지 않게
        **os.environ,
        "RRA_DATA_DIR": str(resolve_data_dir(settings)),
        "RRA_DB_PATH": str(db),
        "RRA_RUNS_DIR": str(data_path(settings, settings.runs_dir, only_prefixed=True).absolute()),
        "RRA_CONFIG_DIR": str(Path(settings.config_dir).absolute()),
    }
    return BackupWatch(
        BackupFolder(folder, db=db, files=BackupFiles()),
        CommandBackup([*command, "--out", str(folder), "--keep", str(cfg.keep)], env=env),
        FileWatchState(feature_data_dir(settings, "backup_watch") / "state.json"),
        notifier,
        cfg,
        tasks=AsyncioTaskRunner(),
        sleep=asyncio.sleep,
        now=system.local_now,
    )
