"""따라잡기 상태 파일 (ADR 0129) — 날짜와 시각만. 못 읽으면 처음부터(마지막 사본부터 다시 본다)."""

from __future__ import annotations

import os
from pathlib import Path

from rra.domain.rules.backup_schedule import WatchState


class FileWatchState:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> WatchState:
        try:
            return WatchState.model_validate_json(self.path.read_bytes())
        except (OSError, ValueError):
            return WatchState()

    def save(self, state: WatchState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(state.model_dump_json().encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
