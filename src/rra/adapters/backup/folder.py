"""정기 백업 폴더 읽기 (ADR 0129) — 사본이 온전한지 파일 이름이 아니라 내용으로 본다.

- 빠른 검사(`is_whole_copy`, 모든 사본): SQLite 머리글이 있고 거기 적힌 크기(쪽 크기 × 쪽 수)가
  파일 크기와 같은가, 제안서 폴더 묶음(`.runs.tar.gz`)이 있고 gzip 머리글이 있는가.
- 깊은 검사(가장 새 사본부터 온전한 것이 나올 때까지): `quick_check` 와 묶음을 끝까지 읽기(CRC).
  쓰는 도중 정전이 나면 크기는 맞고 속이 빈 파일이 남을 수 있어서다. 같은 파일은 다시 읽지 않는다.
"""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import re
import shutil
import sqlite3
import zlib
from datetime import datetime
from pathlib import Path

from rra.application.ports.backup_watch import BackupFilesPort
from rra.domain.rules.backup_archive import RUNS_SUFFIX
from rra.domain.rules.backup_schedule import BackupCopy

_NAME = re.compile(r"rra-(\d{8}-\d{6})\.sqlite")
_MAGIC = b"SQLite format 3\x00"
_CHUNK = 1 << 20


def _runs_of(copy: Path) -> Path:
    return copy.with_name(f"{copy.stem}.{RUNS_SUFFIX}")


def is_whole_copy(copy: Path) -> bool:
    """빠른 검사 — 못 읽으면 온전하지 않은 것."""
    try:
        with copy.open("rb") as f:
            head = f.read(100)
        with _runs_of(copy).open("rb") as f:
            packed = f.read(2) == b"\x1f\x8b"
        size = copy.stat().st_size
    except OSError:
        return False
    if len(head) < 100 or not head.startswith(_MAGIC):
        return False
    page = int.from_bytes(head[16:18], "big")
    page = 65536 if page == 1 else page
    return packed and size > 0 and page * int.from_bytes(head[28:32], "big") == size


def reads_through(copy: Path) -> bool:
    """깊은 검사(빠른 검사도 함께) — 못 읽으면 온전하지 않은 것."""
    if not is_whole_copy(copy):
        return False
    try:
        conn = sqlite3.connect(f"{copy.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        try:
            if conn.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                return False
        finally:
            conn.close()
        with gzip.open(_runs_of(copy), "rb") as f:
            while f.read(_CHUNK):
                pass
    except (sqlite3.Error, OSError, EOFError, zlib.error):
        return False
    return True


class BackupFolder:
    def __init__(self, folder: Path, *, db: Path, files: BackupFilesPort) -> None:
        self.files = files
        self.folder, self.db = Path(folder), Path(db)
        self._deep: dict[tuple, bool] = {}

    async def copies(self) -> list[BackupCopy]:
        return await asyncio.to_thread(self._copies)

    async def space(self) -> tuple[int, int]:
        return await asyncio.to_thread(self._space)

    def _named(self) -> list[tuple[datetime, Path]]:
        """폴더를 못 읽으면 OSError — glob 은 말없이 빈 목록을 내서 "사본이 없다"로 보인다."""
        out = []
        for path in self.folder.iterdir() if self.folder.is_dir() else ():
            found = _NAME.fullmatch(path.name)
            if found is None or path.is_symlink() or not path.is_file():
                continue
            try:
                out.append((datetime.strptime(found.group(1), "%Y%m%d-%H%M%S"), path))
            except ValueError:  # 달력에 없는 날짜
                continue
        return sorted(out, reverse=True)

    def _copies(self) -> list[BackupCopy]:
        rows, proven, seen = [], False, {}
        for at, path in self._named():
            whole = is_whole_copy(path)
            if whole and not proven:
                stats = [p.stat() for p in (path, _runs_of(path))]
                key = (path.name, *((s.st_size, s.st_mtime_ns) for s in stats))
                whole = self._deep[key] if key in self._deep else reads_through(path)
                seen[key] = whole
                proven = whole
            rows.append(BackupCopy(path.name, at, whole))
        self._deep = seen
        return rows

    def _space(self) -> tuple[int, int]:
        with contextlib.suppress(OSError):  # 조각은 못 치워도 크기는 잰다
            if self.folder.is_dir() and self.files.acquire(self.folder):  # 잡으면 치운다
                self.files.release()
        place = self.folder
        while not place.exists():
            place = place.parent
        size = self.db.stat().st_size if self.db.is_file() else 0
        for _, path in self._named()[:1]:
            size = max(size, sum(p.stat().st_size for p in self.folder.glob(f"{path.stem}.*")))
        return shutil.disk_usage(place).free, size
