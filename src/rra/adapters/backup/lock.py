"""백업 폴더 잠금 (ADR 0129) — `<폴더>/.backup.lock` 의 flock. 잡은 프로세스가 죽으면 저절로
풀린다. 파일은 남지만 뜻이 없다."""

from __future__ import annotations

import os
from pathlib import Path

try:  # POSIX 만 — 없으면 잠금 없이 돈다
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

LOCK_NAME = ".backup.lock"


class FolderLock:
    def __init__(self) -> None:
        self._fd: int | None = None

    def acquire(self, folder: Path) -> bool:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
