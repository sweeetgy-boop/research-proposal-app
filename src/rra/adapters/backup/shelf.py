"""백업 사본 폴더의 파일 일 (ADR 0139) — BackupShelfPort. 사본 옆에 두는 기록 파일, 현황 사진 창고
(`photos/`)와 사본마다의 목록, 보관 수를 넘은 사본 지우기.

차례와 판단(무엇을 언제 지울지)은 `usecases/maintain_db`, 이름은 `domain/rules/backup_archive`.
폴더 700, 파일 600. 잠금·제 이름 주기·온전함 검사는 `files.BackupFiles`(ADR 0129).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from rra.domain.rules.backup_archive import PHOTOS_SUFFIX, is_torn

try:  # POSIX 만 — 없으면 살아 있는 복사를 가리지 못하므로 조각을 치우지 않는다
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
_COPYING = ".copying"  # 창고 안에서 쓰는 중인 사진 `.<이름>.<임의 8자>.copying`
_PIECE = re.compile(r"\..+\.[a-z0-9_]{8}\.copying")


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
        for piece in store.rglob(f".*{_COPYING}"):
            if _PIECE.fullmatch(piece.name) and piece.is_file() and not piece.is_symlink():
                _drop_if_dead(piece)

    def add_photo(self, store: Path, rel: str, src: Path) -> tuple[bool, int]:
        dest = store / rel
        if dest.exists() and not _torn(dest, src):
            return False, dest.stat().st_size
        for parent in reversed(dest.relative_to(store).parents[:-1]):
            (store / parent).mkdir(mode=DIR_MODE, exist_ok=True)
        _copy_whole(src, dest)
        return True, dest.stat().st_size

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
        return [
            p.relative_to(store).as_posix()
            for p in sorted(store.rglob("*"))
            if p.is_file() and not _PIECE.fullmatch(p.name)  # 쓰는 중인 것은 사진이 아니다
        ]

    def remove_photo(self, store: Path, rel: str) -> bool:
        file = store / rel
        if not file.is_file():
            return False
        file.unlink()
        return True


def _torn(dest: Path, src: Path) -> bool:
    """창고의 사진이 복사하다 끊긴 것인가. 원본이 없어졌으면 견줄 수 없다 — 창고 것을 둔다."""
    if not dest.is_file():
        return False
    try:
        return is_torn(dest.stat().st_size, src.stat().st_size)
    except FileNotFoundError:
        return False


def _copy_whole(src: Path, dest: Path) -> None:
    """임시 이름으로 끝까지 쓰고 디스크에 내린 뒤 제 이름을 준다 — 창고에 있으면 온전하다. 쓰는
    동안 잠가 두어 다른 백업이 끊긴 조각으로 보고 치우지 않는다."""
    fd, name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=_COPYING, dir=dest.parent)
    try:
        with os.fdopen(fd, "wb") as out:  # mkstemp 는 600 으로 만든다
            if fcntl is not None:
                fcntl.flock(out, fcntl.LOCK_EX)
            with src.open("rb") as body:
                shutil.copyfileobj(body, out)
            out.flush()
            os.fsync(out.fileno())
            os.replace(name, dest)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name)
        raise


def _drop_if_dead(piece: Path) -> None:
    """쓰던 프로세스가 죽은 조각만 지운다 (잠금은 프로세스와 함께 풀린다)."""
    if fcntl is None:  # pragma: no cover
        return
    with contextlib.suppress(OSError):
        fd = os.open(piece, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            piece.unlink()
        finally:
            os.close(fd)
