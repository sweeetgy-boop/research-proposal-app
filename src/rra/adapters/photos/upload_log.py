"""PhotoUploadLogPort 구현 — data/cache/photo_uploads.json {가명: [ISO 시각…]} (숫자·시각뿐, 600).

하루가 지난 시각은 쓸 때마다 지운다. 여러 워커가 함께 쓰므로 파일 잠금(fcntl) 안에서 읽고 쓴다.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from rra.adapters.runs._fs import ensure_dir, write_json

_KEEP = timedelta(hours=26)  # 오늘(현지 날짜 경계 여유)·짧은 창을 덮는다
_MAX_PER_USER = 1000


def _parse(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class FilePhotoUploadLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        ensure_dir(self.path.parent)
        lock = self.path.with_name(f".{self.path.name}.lock")
        fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _load(self) -> dict[str, list[str]]:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {str(k): [str(x) for x in v] for k, v in data.items() if isinstance(v, list)}

    def recent(self, user: str, now: datetime) -> list[datetime]:
        stamps = [_parse(x) for x in self._load().get(user, [])]
        return [t for t in stamps if t is not None and now - t < _KEEP]

    def record(self, user: str, now: datetime) -> None:
        with self._locked():
            data = self._load()
            out: dict[str, list[str]] = {}
            for key, values in data.items():
                kept = [x for x in values if (t := _parse(x)) is not None and now - t < _KEEP]
                if kept:
                    out[key] = kept[-_MAX_PER_USER:]
            out.setdefault(user, []).append(now.isoformat(timespec="seconds"))
            out[user] = out[user][-_MAX_PER_USER:]
            write_json(self.path, out)
