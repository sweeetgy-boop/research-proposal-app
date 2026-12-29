"""전략체계 설정 파일 (ADR 0139) — StrategyFilesPort. `rra strategy promote` 만 쓴다."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import yaml

__all__ = ["StrategyFiles"]


class StrategyFiles:
    def has_file(self, path: Path) -> bool:
        return path.is_file()

    def read(self, path: Path) -> Any:
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def copy(self, src: Path, dest: Path) -> None:
        shutil.copyfile(src, dest)

    def write(self, path: Path, text: str) -> None:
        path.write_text(text, encoding="utf-8")
