"""가짜 모드(RRA_FAKE_LLM=1) 사진 저장소·올리기 기록 — 메모리. 디코딩은 실제 격리 자식을 쓴다
(외부 호출이 없으므로). data/photos 에 쓰지 않는다."""

from __future__ import annotations

import dataclasses
import hashlib
import secrets
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from rra.application.ports.photos import StoredPhoto, SweepReport
from rra.domain.models.photo import is_photo_id
from rra.domain.rules.photo_intake import MIME, PhotoSettings, staging_expired

Item = tuple[bytes, StoredPhoto]


class InMemoryPhotoStore:
    def __init__(self, settings: PhotoSettings | None = None):
        self.settings = settings or PhotoSettings()
        self.staging: dict[str, dict[str, Item]] = {}
        self.runs: dict[tuple[str, str], dict[str, Item]] = {}

    def _now(self) -> datetime:
        return datetime.now(UTC)

    def _live(self, item: Item) -> bool:
        stamp = item[1].uploaded_at
        return stamp is None or not staging_expired(stamp, self._now(), self.settings)

    def stage(self, user: str, data: bytes, meta: StoredPhoto) -> StoredPhoto:
        pid = secrets.token_hex(16)
        stored = dataclasses.replace(
            meta,
            id=pid,
            bytes=len(data),
            uploaded_at=meta.uploaded_at or self._now(),
            sha256=hashlib.sha256(data).hexdigest(),
        )
        self.staging.setdefault(user, {})[pid] = (data, stored)
        return stored

    def staged(self, user: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        box = self.staging.get(user, {})
        return {i: box[i][1] for i in photo_ids if i in box and self._live(box[i])}

    def load_staged(self, user: str, photo_id: str) -> tuple[bytes, str] | None:
        item = self.staging.get(user, {}).get(photo_id)
        if item is None or not self._live(item):
            return None
        return item[0], MIME[item[1].format]

    def delete_staged(self, user: str, photo_id: str) -> bool:
        return self.staging.get(user, {}).pop(photo_id, None) is not None

    def count_staged(self, user: str) -> int:
        return len(self.staging.get(user, {}))

    def adopt(self, user: str, run_id: str, photo_ids: Sequence[str]) -> dict[str, StoredPhoto]:
        folder = self.runs.setdefault((user, run_id), {})
        box = self.staging.get(user, {})
        out: dict[str, StoredPhoto] = {}
        for pid in photo_ids:
            if pid in folder:
                out[pid] = folder[pid][1]
            elif pid in box and self._live(box[pid]):
                folder[pid] = box[pid]
                out[pid] = box[pid][1]
        return out

    def load(self, user: str, run_id: str, photo_id: str) -> tuple[bytes, str] | None:
        if not is_photo_id(photo_id):
            return None
        item = self.runs.get((user, run_id), {}).get(photo_id)
        return None if item is None else (item[0], MIME[item[1].format])

    def count(self, user: str, run_id: str) -> int:
        return len(self.runs.get((user, run_id), {}))

    def delete_run(self, user: str, run_id: str) -> None:
        self.runs.pop((user, run_id), None)

    def sweep(
        self, now: datetime, *, alive: Callable[[str, str], bool], dry_run: bool = False
    ) -> SweepReport:
        report = SweepReport(owners=len(self.staging))
        for box in self.staging.values():
            for pid in list(box):
                stamp = box[pid][1].uploaded_at
                if stamp is not None and staging_expired(stamp, now, self.settings):
                    report.staged_removed += 1
                    if not dry_run:
                        del box[pid]
        for key in [k for k in self.runs if not alive(*k)]:
            report.runs_removed += 1
            if not dry_run:
                del self.runs[key]
        return report

    def backup_files(self) -> list[tuple[str, Path]]:
        return []

    def free_bytes(self) -> int | None:
        return None


class InMemoryPhotoUploadLog:
    def __init__(self) -> None:
        self.stamps: dict[str, list[datetime]] = {}

    def recent(self, user: str, now: datetime) -> list[datetime]:
        return list(self.stamps.get(user, []))

    def record(self, user: str, now: datetime) -> None:
        self.stamps.setdefault(user, []).append(now)
