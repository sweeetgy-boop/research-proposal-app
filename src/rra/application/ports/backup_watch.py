"""빠진 정기 백업 따라잡기 포트 (ADR 0129). 구현은 adapters/backup."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from rra.domain.rules.backup_schedule import BackupCopy, WatchState

RunResult = Literal["ok", "busy", "failed", "timeout"]
BUSY_EXIT = 75  # `rra db backup --skip-if-busy` 가 다른 백업 때문에 하지 않았을 때의 종료 코드


class BackupBusy(Exception):
    """같은 폴더에 다른 백업이 돌고 있다."""


@runtime_checkable
class BackupFolderPort(Protocol):
    async def copies(self) -> list[BackupCopy]:
        """정기 백업 폴더의 사본 — 이름만 보지 않고 온전한지까지 본다. 폴더가 없으면 빈
        목록, 있는데 못 읽으면 OSError."""
        ...

    async def space(self) -> tuple[int, int]:
        """(남은 바이트, 새 사본 하나의 어림 바이트). 앞서 끊긴 백업의 조각을 먼저 치운다 — 다른
        백업이 돌고 있으면 두고 잰다."""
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
class BackupFilesPort(Protocol):
    """백업 폴더의 파일 다루기 — 한 번에 하나, 끝까지 된 것만 제 이름."""

    def acquire(self, folder: Path) -> bool:
        """폴더를 잡는다(프로세스 사이 잠금, 기다리지 않는다). 다른 백업이 잡고 있으면 False.
        잡으면 앞서 끊긴 백업이 남긴 조각을 치운다."""
        ...

    def release(self) -> None: ...

    def start(self, path: Path) -> Path:
        """사본 path 를 만들 임시 이름. path 가 이미 있으면 FileExistsError(덮어쓰지 않는다)."""
        ...

    def publish(self, part: Path, path: Path, extras: Sequence[Path]) -> None:
        """옆 파일과 사본을 디스크까지 내려 쓴 뒤 맨 끝에 path 이름을 준다."""
        ...

    def discard(self, path: Path) -> None:
        """끝내지 못한 사본의 조각을 지운다. 이미 제 이름을 얻은 사본은 두고, 다른 파일은 건드리지
        않는다."""
        ...

    def is_whole(self, path: Path) -> bool:
        """사본이 온전한가 — 끝까지 읽어 본다(깊은 검사)."""
        ...
