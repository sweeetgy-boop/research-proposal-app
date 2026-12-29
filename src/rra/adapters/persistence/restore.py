"""BackupRestorePort 구현 — 복원 대상 폴더 준비·파일 복사·DB 확인 (ADR 0087).

살아 있는 데이터를 덮어쓰지 않는다: 대상이 비어 있지 않으면 거절, 파일은 O_EXCL 로만 만든다.
폴더 700, 파일 600. 링크는 따라가지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

from rra.application.ports.maintenance import ArchiveRejected, RestoreRefused

DIR_MODE = 0o700
FILE_MODE = 0o600
_CHUNK = 1 << 20
_MAX_RECORD = 64 << 10  # 사진 옆 기록은 수백 바이트다


class FileBackupRestore:
    def __init__(self, *, max_listing_bytes: int = 64 << 20):
        self.max_listing_bytes = int(max_listing_bytes)

    def has_file(self, path: Path) -> bool:
        return Path(path).is_file()

    def names(self, folder: Path) -> list[str]:
        return sorted(p.name for p in Path(folder).iterdir())

    def size_of(self, path: Path) -> int | None:
        path = Path(path)
        return path.stat().st_size if path.is_file() and not path.is_symlink() else None

    def read_record(self, path: Path) -> bytes | None:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                body = f.read(_MAX_RECORD + 1)
        except OSError:
            return None
        return body if len(body) <= _MAX_RECORD else None

    def sha256_of(self, path: Path) -> str:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()

    def prepare(self, to: Path) -> None:
        to = Path(to)
        if to.is_symlink():
            raise RestoreRefused("target is a link")
        if to.exists():
            if not to.is_dir() or any(to.iterdir()):
                raise RestoreRefused("target not empty")
        else:
            to.mkdir(parents=True, mode=DIR_MODE)
        os.chmod(to, DIR_MODE)

    def copy_file(self, src: Path, dest: Path) -> int:
        src, dest = Path(src), Path(dest)
        for parent in reversed(dest.parents):
            if parent.is_symlink():
                raise ArchiveRejected("link")
        _ensure_dir(dest.parent)
        fd_in = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
        fd_out = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
        copied = 0
        with os.fdopen(fd_in, "rb") as fin, os.fdopen(fd_out, "wb") as fout:
            while chunk := fin.read(_CHUNK):
                fout.write(chunk)
                copied += len(chunk)
        return copied

    def read_listing(self, path: Path) -> list[tuple[str, int]]:
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                body = f.read(self.max_listing_bytes + 1)
            if len(body) > self.max_listing_bytes:
                raise ArchiveRejected("too_big")
            rows = json.loads(body).get("files") or []
            return [(str(r["path"]), int(r["bytes"])) for r in rows]
        except ArchiveRejected:
            raise
        except (OSError, ValueError, AttributeError, KeyError, TypeError):
            raise ArchiveRejected("corrupt") from None

    def check_db(self, path: Path) -> dict[str, int]:
        try:
            conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
        except sqlite3.Error:
            raise ArchiveRejected("corrupt") from None
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ArchiveRejected("corrupt")
            names = [
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND sql NOT LIKE 'CREATE VIRTUAL%' ORDER BY name"
                )
            ]
            out: dict[str, int] = {}
            for name in names:
                quoted = '"' + name.replace('"', '""') + '"'  # 표 이름은 DB 스키마에서 읽었다
                try:
                    out[name] = int(conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])  # noqa: S608
                except sqlite3.Error:
                    continue  # 확장이 필요한 표 (sqlite-vec 그림자 표 등)
            return out
        except sqlite3.Error:
            raise ArchiveRejected("corrupt") from None
        finally:
            conn.close()


def _ensure_dir(folder: Path) -> None:
    missing = []
    current = folder
    while not current.exists():
        missing.append(current)
        current = current.parent
    for path in reversed(missing):
        path.mkdir(mode=DIR_MODE)
        os.chmod(path, DIR_MODE)
