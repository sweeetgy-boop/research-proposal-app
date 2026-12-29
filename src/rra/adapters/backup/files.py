"""백업 폴더의 파일 다루기 (ADR 0129) — BackupFilesPort.

- 잠금은 `<폴더>/.backup.lock` 의 flock. 잡은 프로세스가 죽으면 저절로 풀린다. 파일은 남지만 뜻이
  없다.
- DB 사본은 숨은 이름(`.<이름>.sqlite.part`)으로 만들고 옆 파일까지 디스크에 내려간 맨 끝에 제
  이름을 준다 — `.sqlite` 가 있으면 그 사본은 끝까지 된 것이다.
"""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

from rra.adapters.backup.folder import reads_through

try:  # POSIX 만 — 없으면 잠금 없이 돈다
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

LOCK_NAME = ".backup.lock"
_STAMPED = re.compile(r".+-\d{8}-\d{6}")
_PART = re.compile(r"\.(?P<copy>.+-\d{8}-\d{6})\.sqlite\.part(-journal|-wal|-shm)?")


def _sync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _drop(folder: Path, copy: str) -> None:
    pieces = list(folder.glob(f".{copy}.*"))  # 조각과 묶음의 임시 파일
    if not (folder / f"{copy}.sqlite").exists():
        pieces += folder.glob(f"{copy}.*")
    for piece in pieces:
        if piece.is_file():
            piece.unlink()


class BackupFiles:
    def __init__(self) -> None:
        self._fd: int | None = None

    def acquire(self, folder: Path) -> bool:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for part in folder.glob(".*.part*"):
                if left := _PART.fullmatch(part.name):
                    _drop(folder, left.group("copy"))
        except BlockingIOError:
            os.close(fd)
            return False
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)  # 닫으면 풀린다
            self._fd = None

    def start(self, path: Path) -> Path:
        if path.exists():
            raise FileExistsError("같은 이름의 사본이 이미 있습니다")
        return path.with_name(f".{path.name}.part")

    def publish(self, part: Path, path: Path, extras: Sequence[Path]) -> None:
        for made in (*extras, part):
            _sync(made)
        os.replace(part, path)
        _sync(path.parent)

    def discard(self, path: Path) -> None:
        if _STAMPED.fullmatch(path.stem):
            _drop(path.parent, path.stem)
        else:  # 사람이 정한 이름 — 비슷한 이름의 다른 파일을 건드리지 않는다
            path.with_name(f".{path.name}.part").unlink(missing_ok=True)

    def is_whole(self, path: Path) -> bool:
        return reads_through(path)
