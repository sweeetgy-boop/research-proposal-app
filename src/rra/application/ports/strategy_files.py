"""전략체계 설정 파일 포트 (ADR 0139). 구현은 adapters/strategy."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class StrategyFilesPort(Protocol):
    def has_file(self, path: Path) -> bool: ...

    def read(self, path: Path) -> Any:
        """설정 파일(YAML)의 값. 비었으면 None, 꼴이 깨졌으면 예외."""
        ...

    def copy(self, src: Path, dest: Path) -> None:
        """내용을 그대로 복사한다 (있으면 덮어쓴다)."""
        ...

    def write(self, path: Path, text: str) -> None: ...
