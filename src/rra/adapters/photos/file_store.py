"""PhotoStorePort 구현 — data/photos 아래 소유자·제안서별 저장본 (계약 3절).

    <root>/                                 (700)
      <소유자>/staging/<id>.jpg|.png        (600) ① 에서 올린 저장본 (보관함)
              staging/<id>.json             (600) 기록 (크기·형식·올린 시각·해시 — 원래 파일 이름
              없음)
              runs/<run_id>/<id>.jpg|.png   (600) 제안서가 쓰는 저장본 (보관함에서 하드 링크, 안
              되면 복사)
              runs/<run_id>/<id>.json
      tmp/                                  (700) 올리는 동안의 이름 없는 임시 파일

소유자·run_id·사진 id 는 정규식으로 검증한 뒤에만 경로에 쓴다 — 그 밖의 값은 "없음" 과 같다.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import os
import re
import secrets
import shutil
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from rra.adapters.runs._fs import ensure_dir, read_json, write_bytes, write_json
from rra.application.ports.photos import StoredPhoto, SweepReport
from rra.domain.models.photo import is_photo_id
from rra.domain.models.run import is_valid_run_id
from rra.domain.rules.photo_intake import EXTENSION, MIME, PhotoSettings, staging_expired

_OWNER = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def _parse(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _meta(raw: dict) -> StoredPhoto:
    return StoredPhoto(
        id=str(raw.get("id") or ""),
        width=int(raw.get("width") or 0),
        height=int(raw.get("height") or 0),
        bytes=int(raw.get("bytes") or 0),
        format=str(raw.get("format") or "jpeg"),
        source_format=str(raw.get("source_format") or "jpeg"),
        uploaded_at=_parse(raw.get("uploaded_at")),
        sha256=str(raw.get("sha256") or ""),
    )


class FilePhotoStore:
    def __init__(
        self,
        root: Path,
        settings: PhotoSettings | None = None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.root = Path(root)
        self.settings = settings or PhotoSettings()
        self._clock = clock

    def __repr__(self) -> str:
        return "FilePhotoStore()"

    # ── 경로 ─────────────────────────────────────────────
    def _owner(self, user: str) -> Path | None:
        return self.root / user if isinstance(user, str) and _OWNER.match(user) else None

    def _staging(self, user: str) -> Path | None:
        owner = self._owner(user)
        return None if owner is None else owner / "staging"

    def _run(self, user: str, run_id: str) -> Path | None:
        owner = self._owner(user)
        if owner is None or not is_valid_run_id(run_id):
            return None
        return owner / "runs" / run_id

    def tmp_dir(self) -> Path:
        """올리는 동안의 임시 파일 폴더 (열자마자 unlink 한다)."""
        ensure_dir(self.root)
        return ensure_dir(self.root / "tmp")

    @staticmethod
    def _read(folder: Path, photo_id: str) -> StoredPhoto | None:
        if not is_photo_id(photo_id):
            return None
        path = folder / f"{photo_id}.json"
        try:
            meta = _meta(read_json(path))
        except (OSError, ValueError):
            return None
        if meta.id != photo_id or meta.format not in EXTENSION:
            return None
        if not (folder / f"{photo_id}.{EXTENSION[meta.format]}").is_file():
            return None
        return meta

    @staticmethod
    def _bytes(folder: Path, meta: StoredPhoto) -> tuple[bytes, str] | None:
        path = folder / f"{meta.id}.{EXTENSION[meta.format]}"
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as f:
            return f.read(), MIME[meta.format]

    # ── 보관함 ───────────────────────────────────────────
    def stage(self, user: str, data: bytes, meta: StoredPhoto) -> StoredPhoto:
        folder = self._staging(user)
        if folder is None:
            raise ValueError("소유자 형식이 올바르지 않습니다.")
        if meta.format not in EXTENSION:
            raise ValueError("저장 형식이 올바르지 않습니다.")
        ensure_dir(self.root)
        ensure_dir(folder.parent)
        ensure_dir(folder)
        while True:
            photo_id = secrets.token_hex(16)
            if not (folder / f"{photo_id}.json").exists():
                break
        stored = dataclasses.replace(
            meta,
            id=photo_id,
            bytes=len(data),
            uploaded_at=meta.uploaded_at or self._clock(),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        write_bytes(folder / f"{photo_id}.{EXTENSION[stored.format]}", data)
        write_json(folder / f"{photo_id}.json", self._record(stored))
        return stored

    @staticmethod
    def _record(meta: StoredPhoto) -> dict:
        return {
            "id": meta.id,
            "width": meta.width,
            "height": meta.height,
            "bytes": meta.bytes,
            "format": meta.format,
            "source_format": meta.source_format,
            "uploaded_at": _iso(meta.uploaded_at),
            "sha256": meta.sha256,
        }

    def staged(self, user: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        folder = self._staging(user)
        if folder is None:
            return {}
        out: dict[str, StoredPhoto] = {}
        for pid in photo_ids:
            meta = self._read(folder, pid)
            if meta is not None and not self._expired(meta):
                out[pid] = meta
        return out

    def _expired(self, meta: StoredPhoto) -> bool:
        stamp = meta.uploaded_at
        return stamp is not None and staging_expired(stamp, self._clock(), self.settings)

    def load_staged(self, user: str, photo_id: str) -> tuple[bytes, str] | None:
        folder = self._staging(user)
        meta = None if folder is None else self._read(folder, photo_id)
        if folder is None or meta is None or self._expired(meta):
            return None
        return self._bytes(folder, meta)

    def delete_staged(self, user: str, photo_id: str) -> bool:
        folder = self._staging(user)
        meta = None if folder is None else self._read(folder, photo_id)
        if folder is None or meta is None:
            return False
        self._remove(folder, meta)
        return True

    @staticmethod
    def _remove(folder: Path, meta: StoredPhoto) -> None:
        for name in (f"{meta.id}.{EXTENSION[meta.format]}", f"{meta.id}.json"):
            with contextlib.suppress(FileNotFoundError):
                (folder / name).unlink()

    def count_staged(self, user: str) -> int:
        folder = self._staging(user)
        if folder is None or not folder.is_dir():
            return 0
        return sum(1 for p in folder.glob("*.json") if is_photo_id(p.stem))

    # ── 제안서 ───────────────────────────────────────────
    def adopt(self, user: str, run_id: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        target = self._run(user, run_id)
        staging = self._staging(user)
        if target is None or staging is None:
            return {}
        out: dict[str, StoredPhoto] = {}
        for pid in dict.fromkeys(photo_ids):
            meta = self._read(target, pid) if target.is_dir() else None
            if meta is not None:
                out[pid] = meta
                continue
            meta = self._read(staging, pid)
            if meta is None or self._expired(meta):
                continue
            ensure_dir(target.parent)
            ensure_dir(target)
            name = f"{pid}.{EXTENSION[meta.format]}"
            dest = target / name
            try:
                os.link(staging / name, dest)
            except FileExistsError:
                pass
            except OSError:
                shutil.copyfile(staging / name, dest)
                os.chmod(dest, 0o600)
            write_json(target / f"{pid}.json", self._record(meta))
            out[pid] = meta
        return out

    def load(self, user: str, run_id: str, photo_id: str) -> tuple[bytes, str] | None:
        folder = self._run(user, run_id)
        meta = None if folder is None else self._read(folder, photo_id)
        if folder is None or meta is None:
            return None
        return self._bytes(folder, meta)

    def meta(self, user: str, run_id: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        """제안서 폴더에 있는 사진의 기록 (크기를 덮어쓸 때)."""
        folder = self._run(user, run_id)
        if folder is None:
            return {}
        out = {}
        for pid in photo_ids:
            meta = self._read(folder, pid)
            if meta is not None:
                out[pid] = meta
        return out

    def count(self, user: str, run_id: str) -> int:
        folder = self._run(user, run_id)
        if folder is None or not folder.is_dir():
            return 0
        return sum(1 for p in folder.glob("*.json") if is_photo_id(p.stem))

    def delete_run(self, user: str, run_id: str) -> None:
        folder = self._run(user, run_id)
        if folder is not None and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)

    # ── 정리·백업 ────────────────────────────────────────
    def _owners(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and _OWNER.match(p.name))

    def sweep(
        self, now: datetime, *, alive: Callable[[str, str], bool], dry_run: bool = False
    ) -> SweepReport:
        report = SweepReport()
        for user in self._owners():
            report.owners += 1
            staging = self._staging(user)
            if staging is not None and staging.is_dir():
                for path in sorted(staging.glob("*.json")):
                    meta = self._read(staging, path.stem)
                    if meta is None:  # 짝이 없는 기록·깨진 기록 — 같이 지운다
                        if not dry_run:
                            self._remove_orphan(staging, path.stem)
                        report.staged_removed += 1
                        continue
                    stamp = meta.uploaded_at
                    if stamp is None or staging_expired(stamp, now, self.settings):
                        if not dry_run:
                            self._remove(staging, meta)
                        report.staged_removed += 1
                    else:
                        report.kept += 1
                if not dry_run:
                    self._remove_stray(staging)
            runs = (self._owner(user) or Path("/nonexistent")) / "runs"
            if runs.is_dir():
                for folder in sorted(runs.iterdir()):
                    if not folder.is_dir() or not is_valid_run_id(folder.name):
                        continue
                    try:
                        keep = alive(user, folder.name)
                    except Exception as exc:  # 판단할 수 없으면 지우지 않는다
                        report.errors.append(type(exc).__name__)
                        continue
                    if not keep:
                        if not dry_run:
                            shutil.rmtree(folder, ignore_errors=True)
                        report.runs_removed += 1
        tmp = self.root / "tmp"
        if tmp.is_dir() and not dry_run:  # 올리다 죽은 임시 파일 (이름 있는 채로 남은 것)
            for leftover in tmp.iterdir():
                with contextlib.suppress(OSError):
                    leftover.unlink()
        return report

    @staticmethod
    def _remove_orphan(folder: Path, stem: str) -> None:
        if not is_photo_id(stem):
            with contextlib.suppress(OSError):
                (folder / f"{stem}.json").unlink()
            return
        for ext in ("json", *EXTENSION.values()):
            with contextlib.suppress(FileNotFoundError):
                (folder / f"{stem}.{ext}").unlink()

    @staticmethod
    def _remove_stray(folder: Path) -> None:
        """기록(.json) 없이 남은 그림 파일."""
        for path in folder.iterdir():
            if path.suffix in (".jpg", ".png") and not (folder / f"{path.stem}.json").exists():
                with contextlib.suppress(OSError):
                    path.unlink()

    def backup_files(self) -> list[tuple[str, Path]]:
        out: list[tuple[str, Path]] = []
        for user in self._owners():
            runs = self.root / user / "runs"
            if not runs.is_dir():
                continue
            for folder in sorted(runs.iterdir()):
                if not folder.is_dir() or not is_valid_run_id(folder.name):
                    continue
                for path in sorted(folder.iterdir()):
                    if path.is_file() and is_photo_id(path.stem) and not path.is_symlink():
                        out.append((f"{user}/runs/{folder.name}/{path.name}", path))
        return out

    def free_bytes(self) -> int | None:
        probe = self.root if self.root.exists() else self.root.parent
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        try:
            return shutil.disk_usage(probe).free
        except OSError:
            return None
