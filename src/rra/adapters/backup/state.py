"""살펴보는 일의 상태 파일 — 빠진 백업 따라잡기(ADR 0129), 주간 사진 점검(ADR 0144). 날짜와 시각,
건수만. 못 읽으면 처음부터."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel

from rra.domain.rules.backup_schedule import WatchState
from rra.domain.rules.photo_audit import PhotoAuditState


class _StateFile[State: BaseModel]:
    kind: type[State]

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load(self) -> State:
        try:
            return self.kind.model_validate_json(self.path.read_bytes())
        except (OSError, ValueError):
            return self.kind()

    def save(self, state: State) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(state.model_dump_json().encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)


class FileWatchState(_StateFile[WatchState]):
    kind = WatchState


class FilePhotoAuditState(_StateFile[PhotoAuditState]):
    kind = PhotoAuditState
