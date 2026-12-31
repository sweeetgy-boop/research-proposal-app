"""서버에서 큰 작업이 도는지 보기만 한다 (ADR 0147·0153).

백업은 `<백업 폴더>/.backup.lock` 의 flock(ADR 0129), 배포·되돌리기는 `<데이터 폴더>/deploy/.lock`
폴더와 그 안의 pid(ADR 0126)다. 제안서·연구보고서·정기 보고서는 조립이 준 함수로 묻는다.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path

from rra.adapters.backup.files import LOCK_NAME
from rra.adapters.runs.locks import is_locked
from rra.application.ports.server_work import ServerWork

logger = logging.getLogger("rra.periodical")


class ServerLocks:
    """ServerWorkPort 구현."""

    def __init__(
        self,
        *,
        backups: Path,
        deploy_lock: Path,
        others: Mapping[ServerWork, Callable[[], bool]] | None = None,
    ):
        self._deploy = Path(deploy_lock)
        lock = Path(backups) / LOCK_NAME
        self._asks: dict[ServerWork, Callable[[], bool]] = {
            "backup": lambda: is_locked(lock),
            "deploy": self._deploying,
            **(others or {}),
        }

    def running(self) -> set[ServerWork]:
        return {name for name, ask in self._asks.items() if self._ask(name, ask)}

    def _ask(self, name: ServerWork, ask: Callable[[], bool]) -> bool:
        try:
            return ask()
        except Exception as e:  # 한 기록이 깨져 있다고 예약이 멈추지 않게
            logger.warning("periodical.schedule.unknown work=%s kind=%s", name, type(e).__name__)
            return False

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
