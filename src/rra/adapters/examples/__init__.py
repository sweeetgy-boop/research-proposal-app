"""예시 과제 자료 어댑터 (ADR 0130) — 저장소에 든 자료 파일을 읽기만 한다."""

from .files import FileExampleLibrary
from .memory import MemoryExampleLibrary

__all__ = ["FileExampleLibrary", "MemoryExampleLibrary"]
