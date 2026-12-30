"""백업과 배포가 도는지 — 각자의 잠금을 보기만 한다 (ADR 0147).

백업은 `<백업 폴더>/.backup.lock` 의 flock(ADR 0129), 배포·되돌리기는 `<데이터 폴더>/deploy/.lock`
폴더와 그 안의 pid(ADR 0126)다.
"""

from __future__ import annotations

import os
from pathlib import Path

from rra.adapters.backup.files import LOCK_NAME
from rra.adapters.runs.locks import is_locked
from rra.application.ports.server_work import ServerWork


class ServerLocks:
    """ServerWorkPort 구현."""

    def __init__(self, *, backups: Path, deploy_lock: Path):
        self._backup, self._deploy = Path(backups) / LOCK_NAME, Path(deploy_lock)

    def running(self) -> set[ServerWork]:
        out: set[ServerWork] = set()
        try:
            if is_locked(self._backup):
                out.add("backup")
        except OSError:
            pass
        if self._deploying():
            out.add("deploy")
        return out

    def _deploying(self) -> bool:
        if not self._deploy.is_dir():
            return False
        try:
            pid = int((self._deploy / "pid").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._deploy.is_dir()  # 폴더를 만들고 번호를 적기 전이다
        except (OSError, ValueError):
            return False
        try:
            os.kill(pid, 0)  # 신호를 보내지 않고 있는지만 본다
        except PermissionError:
            return True
        except (OSError, OverflowError):
            return False  # 죽은 배포가 남긴 폴더
        return pid > 0
