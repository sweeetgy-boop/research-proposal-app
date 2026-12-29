"""올리는 동안의 이름 없는 임시 파일 (ADR 0086·0139) — PhotoSpoolPort."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import IO


class PhotoSpool:
    """folder 는 데이터 폴더 안(같은 디스크) — 처음 올릴 때 만든다(700, 바로 윗폴더도). None 이면
    시스템 임시 폴더."""

    def __init__(self, folder: Path | None = None) -> None:
        self.folder = Path(folder) if folder is not None else None

    def take(self) -> IO[bytes]:
        if self.folder is not None:
            for place in (self.folder.parent, self.folder):
                place.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.chmod(place, 0o700)
        # 이름 없는 임시 파일 — POSIX 에서는 만들자마자 unlink 된다
        return tempfile.TemporaryFile(dir=self.folder, buffering=0)  # noqa: SIM115 — fd 를 자식에 넘긴다
