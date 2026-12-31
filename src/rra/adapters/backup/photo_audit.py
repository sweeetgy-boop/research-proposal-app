"""PhotoAuditPort 구현 (ADR 0144) — 원본 사진 폴더와 백업 창고를 읽기 전용으로 연다. 링크는
따라가지 않는다. 한 번에 사진 한 장, chunk 바이트씩 읽는다. backups 가 None 이면
백업 폴더를 열지 않고 원본만 본다(ADR 0154)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from collections.abc import Iterable, Iterator
from pathlib import Path

from rra.application.ports.photo_audit import PhotoPlaces
from rra.domain.rules.backup_archive import (
    DOUBT_FILE,
    PHOTO_STORE,
    PHOTOS_SUFFIX,
    PhotoRecord,
    photo_record,
)
from rra.domain.rules.photo_audit import UNREADABLE, Side, photo_key

_MAX_RECORD = 64 << 10


class PhotoAuditReader:
    def __init__(self, photos: Path, backups: Path | None, *, chunk: int) -> None:
        self.photos, self.chunk = Path(photos), chunk
        self.backups = None if backups is None else Path(backups)

    async def places(self) -> PhotoPlaces:
        return await asyncio.to_thread(self._places)

    async def look(self, key: str) -> tuple[Side, Side]:
        return await asyncio.to_thread(self._look, key)

    async def daily_doubtful(self) -> int:
        return await asyncio.to_thread(self._doubtful)

    def _places(self) -> PhotoPlaces:
        live = list(_names(self.photos))
        kept = [] if self.backups is None else list(_names(self.backups / PHOTO_STORE))
        rels, broken = self._listed()
        listed = _photos(rels)
        here = {key for rel in (*live, *kept) if (key := photo_key(rel))}  # 기록만 남은 자리도
        return PhotoPlaces(
            sorted(here | listed),
            listed,
            len(_photos(kept)),
            self.photos.is_dir(),
            broken,
            self.backups is not None,
        )

    def _listed(self) -> tuple[list[str], int]:
        rels, broken = [], 0
        if self.backups is None:
            return rels, broken
        for path in self.backups.glob(f"*.{PHOTOS_SUFFIX}"):
            try:
                rels += [str(row["path"]) for row in json.loads(path.read_bytes())["files"]]
            except FileNotFoundError:  # 그 사이 보관 정리로 지워졌다
                continue
            except (OSError, ValueError, KeyError, TypeError):
                broken += 1
        return rels, broken

    def _doubtful(self) -> int:
        if self.backups is None:
            return 0
        try:
            found = json.loads((self.backups / DOUBT_FILE).read_bytes())["doubtful"]
        except (OSError, ValueError, KeyError, TypeError):
            return 0
        return found if type(found) is int and found > 0 else 0

    def _look(self, key: str) -> tuple[Side, Side]:
        source = self._side(self.photos, key)
        if self.backups is None:
            return source, Side()
        return source, self._side(self.backups / PHOTO_STORE, key)

    def _side(self, root: Path, key: str) -> Side:
        photos = (self._photo(root / f"{key}{ext}") for ext in (".jpg", ".png"))
        beside = root / f"{key}.json"
        try:
            with _open(beside) as f:
                body = f.read(_MAX_RECORD)
        except FileNotFoundError:
            body = None
        except OSError:
            body = b""
        return Side(next(filter(None, photos), None), photo_record(body), body is not None)

    def _photo(self, path: Path) -> PhotoRecord | None:
        digest, size = hashlib.sha256(), 0
        try:
            with _open(path) as f:
                while chunk := f.read(self.chunk):
                    digest.update(chunk)
                    size += len(chunk)
        except FileNotFoundError:
            return None
        except OSError:
            return UNREADABLE
        return PhotoRecord(size, digest.hexdigest())


def _photos(rels: Iterable[str]) -> frozenset[str]:
    """사진 파일의 자리만 (기록 제외)."""
    return frozenset(k for rel in rels if not rel.endswith(".json") and (k := photo_key(rel)))


def _open(path: Path):
    return os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb", buffering=0)


def _names(root: Path) -> Iterator[str]:
    """`<소유자>/runs/<제안서>/<파일>` — 훑는 사이에 지워진 폴더는 건너뛴다."""
    for runs in (owner / "runs" for owner in _folders(root)):
        for folder in _folders(runs):
            for path in _children(folder):
                yield path.relative_to(root).as_posix()


def _folders(path: Path) -> list[Path]:
    return [p for p in _children(path) if p.is_dir() and not p.is_symlink()]


def _children(path: Path) -> list[Path]:
    try:
        return list(path.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []
