"""안쪽 층의 파일 포트 가짜 (ADR 0139) — 디스크 없이. 진짜와 같은 계약 시험을 지난다
(`tests/contracts/test_file_ports.py`)."""

from __future__ import annotations

import tempfile
from hashlib import sha256
from pathlib import Path, PurePath

import yaml

from rra.application.ports.maintenance import StoredCopy
from rra.domain.rules.backup_archive import (
    DOUBT_FILE,
    photo_record,
    record_beside,
    stored_photo_action,
    stored_record_action,
)


class MemoryShelf:
    """백업 사본 폴더 — `files` 는 경로 → 내용. `log` 에 부른 차례를 남긴다."""

    def __init__(self, files=None):
        self.files: dict[Path, bytes] = {Path(k): v for k, v in (files or {}).items()}
        self.stores: set[Path] = set()
        self.listings: dict[Path, list | None] = {}
        self.log: list[str] = []

    def copies(self, folder, stem):
        return [
            p
            for p in self.files
            if p.parent == folder and PurePath(p.name).match(f"{stem}-*.sqlite")
        ]

    def remove_copy(self, copy):
        self.log.append(f"remove {copy.name}")
        del self.files[copy]
        for box in (self.files, self.listings):
            for p in [p for p in box if p.parent == copy.parent]:
                if p.name.startswith(f"{copy.stem}."):
                    del box[p]

    def add_file(self, src, dest):
        self.log.append(f"add {dest.name}")
        if src not in self.files:
            return False
        self.files[dest] = self.files[src]
        return True

    def open_store(self, store):
        self.stores.add(store)

    def add_photo(self, store, rel, src):
        stored, body = self.files.get(store / rel), self.files.get(src)
        beside = [(p.parent / (record_beside(p.name) or "")) for p in (src, store / rel)]
        records = [photo_record(self.files.get(p)) for p in beside if record_beside(rel)]
        record = next(filter(None, records), None)
        action = "copy"
        if stored is not None:
            sizes = len(stored), None if body is None else len(body)
            pair = lambda: (photo_record(stored), photo_record(body))  # noqa: E731
            action = stored_photo_action(
                len(stored),
                None if body is None else len(body),
                record,
                stored_digest=lambda: sha256(stored).hexdigest(),
                source_digest=lambda: sha256(body).hexdigest(),
            )
            if rel.endswith(".json"):
                action = stored_record_action(*sizes, records=pair)
        if action == "copy":
            self.files[store / rel] = self.files[src]
        size = len(self.files[store / rel])
        wrong = record is not None and size != record.bytes
        return StoredCopy(action == "copy", size, action == "doubt" or wrong)

    def write_listing(self, listing, rows):
        self.log.append(f"list {listing.name}")
        self.listings[listing] = list(rows)

    def note_doubtful(self, folder, count):
        if count or folder / DOUBT_FILE in self.files:
            self.files[folder / DOUBT_FILE] = f'{{"doubtful": {count}}}'.encode()

    def listed_photos(self, folder):
        found = [rows for p, rows in self.listings.items() if p.parent == folder]
        return None if None in found else {rel for rows in found for rel, _size in rows}

    def has_store(self, store):
        return store in self.stores

    def stored_photos(self, store):
        return sorted(p.relative_to(store).as_posix() for p in self.files if store in p.parents)

    def remove_photo(self, store, rel):
        return self.files.pop(store / rel, None) is not None


class MemoryStrategyFiles:
    def __init__(self, files=None):
        self.files: dict[Path, str] = {Path(k): v for k, v in (files or {}).items()}

    def has_file(self, path):
        return path in self.files

    def read(self, path):
        return yaml.safe_load(self.files[path])

    def copy(self, src, dest):
        self.files[dest] = self.files[src]

    def write(self, path, text):
        self.files[path] = text


class FakeSpool:
    """시스템 임시 폴더의 이름 없는 파일 — 데이터 폴더를 만들지 않는다."""

    def __init__(self):
        self.taken = []

    def take(self):
        self.taken.append(tempfile.TemporaryFile(buffering=0))  # noqa: SIM115
        return self.taken[-1]
