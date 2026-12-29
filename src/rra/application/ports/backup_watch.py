"""빠진 정기 백업 따라잡기 포트 (ADR 0129). 구현은 adapters/backup."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from rra.domain.rules.backup_schedule import BackupCopy, WatchState

RunResult = Literal["ok", "busy", "failed", "timeout"]


class BackupBusy(Exception):
    """같은 폴더에 다른 백업이 돌고 있다."""


@runtime_checkable
class BackupFolderPort(Protocol):
    async def copies(self) -> list[BackupCopy]:
        """정기 백업 폴더의 사본 — 이름만 보지 않고 온전한지까지 본다. 폴더가 없으면 빈 목록."""
        ...

    async def space(self) -> tuple[int, int]:
        """(남은 바이트, 새 사본 하나의 어림 바이트)."""
        ...


@runtime_checkable
class BackupRunnerPort(Protocol):
    async def run(self, timeout: float) -> RunResult:
        """정기 백업과 같은 백업을 한 번. 시간을 넘기거나 취소되면 멈춘다. 예외를 내지 않는다."""
        ...


@runtime_checkable
class WatchStatePort(Protocol):
    def load(self) -> WatchState: ...

    def save(self, state: WatchState) -> None: ...


@runtime_checkable
class BackupLockPort(Protocol):
    """백업 폴더 하나에 백업은 한 번에 하나 — 프로세스 사이의 잠금."""

    def acquire(self, folder: Path) -> bool:
        """잡았으면 True, 다른 백업이 잡고 있으면 False (기다리지 않는다)."""
        ...

    def release(self) -> None: ...
