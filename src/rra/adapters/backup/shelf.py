"""백업 사본 폴더의 파일 일 (ADR 0139) — BackupShelfPort. 사본 옆에 두는 기록 파일, 현황 사진 창고
(`photos/`)와 사본마다의 목록, 보관 수를 넘은 사본 지우기.

차례와 판단(무엇을 언제 지울지)은 `usecases/maintain_db`, 이름은 `domain/rules/backup_archive`.
폴더 700, 파일 600. 잠금·제 이름 주기·온전함 검사는 `files.BackupFiles`(ADR 0129).
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Sequence
from pathlib import Path

from rra.domain.rules.backup_archive import PHOTOS_SUFFIX

DIR_MODE = 0o700
FILE_MODE = 0o600


class BackupShelf:
    # ── 사본과 옆 파일 ─────────────────────────────────────
    def copies(self, folder: Path, stem: str) -> list[Path]:
        return [p for p in folder.glob(f"{stem}-*.sqlite") if p.is_file()]

    def remove_copy(self, copy: Path) -> None:
        copy.unlink()
        for side in copy.parent.glob(f"{copy.stem}.*"):  # 그 사본에 딸린 기록 파일도
            if side != copy and side.is_file():
                side.unlink()

    def add_file(self, src: Path, dest: Path) -> bool:
        if not src.is_file():
            return False
        shutil.copyfile(src, dest)
        os.chmod(dest, FILE_MODE)
        return True

    # ── 사진 창고 ──────────────────────────────────────────
    def open_store(self, store: Path) -> None:
        store.mkdir(mode=DIR_MODE, exist_ok=True)
        os.chmod(store, DIR_MODE)

    def add_photo(self, store: Path, rel: str, src: Path) -> tuple[bool, int]:
        dest = store / rel
        copied = not dest.exists()
        if copied:
            for parent in reversed(dest.relative_to(store).parents[:-1]):
                (store / parent).mkdir(mode=DIR_MODE, exist_ok=True)
            shutil.copyfile(src, dest)
            os.chmod(dest, FILE_MODE)
        return copied, dest.stat().st_size

    def write_listing(self, listing: Path, rows: Sequence[tuple[str, int]]) -> None:
        files = [{"path": rel, "bytes": size} for rel, size in rows]
        listing.write_text(json.dumps({"files": files}, ensure_ascii=False), encoding="utf-8")
        os.chmod(listing, FILE_MODE)

    def listed_photos(self, folder: Path) -> set[str] | None:
        wanted: set[str] = set()
        for listing in folder.glob(f"*.{PHOTOS_SUFFIX}"):
            try:
                rows = json.loads(listing.read_text(encoding="utf-8")).get("files") or []
            except (OSError, ValueError, AttributeError):
                return None
            wanted |= {str(r.get("path")) for r in rows if isinstance(r, dict)}
        return wanted

    def has_store(self, store: Path) -> bool:
        return store.is_dir()

    def stored_photos(self, store: Path) -> list[str]:
        return [p.relative_to(store).as_posix() for p in sorted(store.rglob("*")) if p.is_file()]

    def remove_photo(self, store: Path, rel: str) -> bool:
        file = store / rel
        if not file.is_file():
            return False
        file.unlink()
        return True
