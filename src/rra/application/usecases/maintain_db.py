"""DB 유지보수 유스케이스 — 재색인(`rra reindex`)·백업(`rra db backup`)·복원(`rra db restore`).

백업 보관: 같은 폴더의 `<stem>-YYYYMMDD-HHMMSS.sqlite` 중 최신 keep 벌만 남기고 나머지를 지운다.
지우는 대상은 자기 이름 규칙에 맞는 파일, 그리고 방금 만든 사본과 같은 폴더 안에서만.
사본마다 run 폴더 묶음(`<stem>.runs.tar.gz`, ADR 0087)이 옆에 붙고 사본과 함께 지워진다 —
사본 하나(+ 사진 창고)로 DB·run 기록·사진을 같은 시점으로 되살린다(`RestoreBackup`).
알림 폴더 묶음(`<stem>.notifications.tar.gz`, ADR 0093)도 같은 방식으로 옆에 붙는다 — 알림함·알림
설정(직원이 넣은 사내 업무메일 주소)·메일 실패 기록·하루 한 번 할 일의 마지막 실행.
기능 데이터 묶음(`<stem>.<이름>.tar.gz`, ADR 0102)도 같은 구현으로 붙는다 — 이름과 데이터 폴더 안
상대 경로는 조립이 정한다(오류·건의 접수 `feedback` → `feedback/reports`, 기한 알림 보낸 기록
`deadlines` → `deadlines`). 복원은 `<대상>/data/<상대 경로>/` 로 푼다.

쓰다 만 사본(ADR 0129): DB 사본은 숨은 이름(`.<이름>.sqlite.part`)으로 만들고, 옆 파일까지 다 되어
디스크에 내려간 **맨 끝에** 제 이름으로 바꾼다 — `.sqlite` 가 있으면 그 사본은 끝까지 된 것이다.
도중에 꺼져 남은 조각은 같은 폴더의 다음 백업이 치운다. 한 폴더에 백업은 한 번에 하나(잠금).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from rra.application.ports.backup_watch import BackupBusy, BackupLockPort
from rra.application.ports.maintenance import (
    ArchiveRejected,
    BackupRestorePort,
    DatabaseMaintenancePort,
    RunArchivePort,
)
from rra.application.ports.photos import PhotoStorePort
from rra.domain.rules.backup_archive import (
    NOTIFICATIONS_SUFFIX,
    PHOTO_STORE,
    RUNS_SUFFIX,
    feature_archive_file,
    safe_relpath,
    sidecar,
    valid_feature_archive,
)
from rra.domain.rules.backup_schedule import to_remove

_STAMP = re.compile(r"^(?P<stem>.+)-\d{8}-\d{6}\.sqlite$")
_PART = re.compile(r"^\.(?P<copy>.+-\d{8}-\d{6})\.sqlite\.part(-journal|-wal|-shm)?$")


def _sync(path: Path) -> None:
    """정전에도 남게 디스크까지 내려 쓴다 (폴더도 받는다)."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _drop_copy(folder: Path, copy: str) -> None:
    """끝나지 않은 사본의 조각을 지운다 — 제 이름의 `.sqlite` 가 있으면 옆 파일은 두고 조각만."""
    if not (folder / f"{copy}.sqlite").exists():
        for side in folder.glob(f"{copy}.*"):
            if side.is_file():
                side.unlink()
    for part in folder.glob(f".{copy}.*"):  # 조각과 묶음의 임시 파일
        if part.is_file():
            part.unlink()


@dataclass(frozen=True)
class FeatureArchive:
    """기능 데이터 폴더 하나의 묶음 (ADR 0102). archive 는 그 폴더를 묶고 푸는 구현,
    rel 은 복원 때 `<대상>/data/` 아래 상대 경로(예: "feedback/reports")."""

    archive: RunArchivePort
    rel: str

    def __post_init__(self) -> None:
        if not safe_relpath(self.rel):
            raise ValueError("unsafe feature archive path")


def _checked(features: Mapping[str, FeatureArchive] | None) -> dict[str, FeatureArchive]:
    out = dict(features or {})
    for name in out:
        if not valid_feature_archive(name):
            raise ValueError("invalid feature archive name")
    return out


@dataclass(frozen=True)
class BackupReport:
    path: Path
    kept: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    extras: list[Path] = field(default_factory=list)  # 사본 옆에 둔 기록 파일 (스냅샷 manifest 등)
    # 현황 사진(ADR 0086): 창고 photos/ 에 새로 복사한 수·이 사본의 목록 수·정리한 수 (건수만)
    photos: dict[str, int] = field(default_factory=dict)
    # run 폴더 묶음(ADR 0087): {"runs", "files", "bytes", "skipped"} — 건수만
    runs: dict[str, int] = field(default_factory=dict)
    # 알림 폴더 묶음(ADR 0093): {"files", "bytes", "skipped"} — 건수만
    notifications: dict[str, int] = field(default_factory=dict)
    # 기능 데이터 묶음(ADR 0102): {이름: {"files", "bytes", "skipped"}} — 건수만
    features: dict[str, dict[str, int]] = field(default_factory=dict)


class ReindexDocuments:
    def __init__(self, db: DatabaseMaintenancePort):
        self.db = db

    async def __call__(self) -> dict[str, Any]:
        return await self.db.reindex()


class BackupDatabase:
    """out 이 디렉터리(또는 .sqlite 가 아닌 경로)면 `rra-YYYYMMDD-HHMMSS.sqlite` 이름을 붙인다."""

    def __init__(
        self,
        db: DatabaseMaintenancePort,
        *,
        clock: Callable[[], datetime] = datetime.now,
        extra_files: Sequence[Path] = (),
        photos: PhotoStorePort | None = None,
        before: Callable[[], object] | None = None,
        runs: RunArchivePort | None = None,
        notifications: RunArchivePort | None = None,
        feature_archives: Mapping[str, FeatureArchive] | None = None,
        lock: BackupLockPort | None = None,
        is_whole: Callable[[Path], bool] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.db = db
        self.lock = lock  # 한 폴더에 백업은 한 번에 하나 (ADR 0129)
        self.is_whole = is_whole  # 회전 때 잘못된 사본부터 지운다 — 없으면 오래된 것부터
        self._sleep = sleep
        self.clock = clock
        self.extra_files = [Path(p) for p in extra_files]  # 사본 옆에 같이 두는 작은 기록 파일
        # 현황 사진 — 창고 하나(photos/, 없는 것만 복사) + 사본마다 목록(<stem>.photos.json)
        self.photos = photos
        self.before = before  # 백업 전에 한 번 (사진 보관함 72시간 정리)
        self.runs = runs  # run 폴더 묶음 — 사본마다 <stem>.runs.tar.gz (ADR 0087)
        # 알림 폴더 묶음 — 사본마다 <stem>.notifications.tar.gz (ADR 0093, 같은 묶기·풀기 구현)
        self.notifications = notifications
        # 기능 데이터 묶음 — 사본마다 <stem>.<이름>.tar.gz (ADR 0102, 같은 묶기·풀기 구현)
        self.feature_archives = _checked(feature_archives)

    async def __call__(
        self, out: str | Path, *, keep: int = 7, stem: str = "rra", wait_seconds: float = 0
    ) -> BackupReport:
        """같은 폴더에 다른 백업이 돌고 있으면 wait_seconds 까지 기다리고, 넘으면 BackupBusy."""
        target = Path(out)
        if target.suffix == ".sqlite" or self.lock is None:
            return await self._run(target, keep=keep, stem=stem)
        waited = 0.0
        while not self.lock.acquire(target):
            if waited >= wait_seconds:
                raise BackupBusy
            await self._sleep(1)
            waited += 1
        try:
            for part in target.glob(".*.part*"):
                if left := _PART.match(part.name):
                    _drop_copy(target, left.group("copy"))
            return await self._run(target, keep=keep, stem=stem)
        finally:
            self.lock.release()

    async def _run(self, target: Path, *, keep: int, stem: str) -> BackupReport:
        if target.suffix != ".sqlite":
            target = target / f"{stem}-{self.clock():%Y%m%d-%H%M%S}.sqlite"
        if target.exists():
            raise FileExistsError("backup copy exists")
        if self.before is not None:
            self.before()
        try:
            return await self._write(target, keep=keep)
        except BaseException:
            if _STAMP.match(target.name):
                _drop_copy(target.parent, target.stem)
            else:  # 사람이 정한 이름 — 비슷한 이름의 다른 파일을 건드리지 않는다
                target.with_name(f".{target.name}.part").unlink(missing_ok=True)
            raise

    async def _write(self, path: Path, *, keep: int) -> BackupReport:
        """옆 파일까지 만든 뒤 맨 끝에 `.sqlite` 이름을 준다."""
        part = await self.db.backup(path.with_name(f".{path.name}.part"))
        extras = self._copy_extras(path)
        photos: dict[str, int] = {}
        if self.photos is not None:
            listing, photos = self._copy_photos(path)
            extras.append(listing)
        runs: dict[str, int] = {}
        if self.runs is not None:
            archive = path.parent / f"{path.stem}.{RUNS_SUFFIX}"
            runs = self.runs.pack(archive)
            extras.append(archive)
        notifications: dict[str, int] = {}
        if self.notifications is not None:
            archive = path.parent / f"{path.stem}.{NOTIFICATIONS_SUFFIX}"
            packed = self.notifications.pack(archive)
            notifications = {k: packed.get(k, 0) for k in ("files", "bytes", "skipped")}
            extras.append(archive)
        features: dict[str, dict[str, int]] = {}
        for name, feature in self.feature_archives.items():
            archive = path.parent / feature_archive_file(path.stem, name)
            packed = feature.archive.pack(archive)
            features[name] = {k: packed.get(k, 0) for k in ("files", "bytes", "skipped")}
            extras.append(archive)
        for made in (*extras, part):
            _sync(made)
        os.replace(part, path)
        _sync(path.parent)
        m = _STAMP.match(path.name)
        if m is None or keep <= 0:
            return BackupReport(
                path=path,
                extras=extras,
                photos=photos,
                runs=runs,
                notifications=notifications,
                features=features,
            )
        family = sorted(
            (
                p
                for p in path.parent.glob(f"{m.group('stem')}-*.sqlite")
                if _STAMP.match(p.name) and p.is_file()
            ),
            key=lambda p: p.name,
        )
        whole = self.is_whole or (lambda _path: True)
        names = to_remove([(p.name, whole(p)) for p in family], keep, current=path.name)
        removed = [p for p in family if p.name in names]
        for old in removed:
            old.unlink()
            for side in old.parent.glob(f"{old.stem}.*"):  # 그 사본에 딸린 기록 파일도
                if side != old and side.is_file():
                    side.unlink()
        if self.photos is not None and removed:
            photos["pruned"] = self._prune_photos(path.parent)
        return BackupReport(
            path=path,
            kept=[p for p in family if p not in removed],
            removed=removed,
            extras=extras,
            photos=photos,
            runs=runs,
            notifications=notifications,
            features=features,
        )

    def _copy_photos(self, path: Path) -> tuple[Path, dict[str, int]]:
        """제안서 사진 파일을 창고(사본 폴더의 photos/)에 같은 상대 경로로, 없는 것만 복사하고 이
        사본의
        목록(상대 경로·크기)을 남긴다. 사진 파일은 바뀌지 않으므로 날마다 통째로 복사하지 않는다."""
        assert self.photos is not None  # noqa: S101 — 호출자가 확인했다
        store = path.parent / "photos"
        store.mkdir(mode=0o700, exist_ok=True)
        os.chmod(store, 0o700)
        rows: list[dict[str, object]] = []
        copied = 0
        for rel, src in self.photos.backup_files():
            dest = store / rel
            if ".." in Path(rel).parts or Path(rel).is_absolute():
                continue
            if not dest.exists():
                for parent in reversed(dest.relative_to(store).parents[:-1]):
                    folder = store / parent
                    folder.mkdir(mode=0o700, exist_ok=True)
                shutil.copyfile(src, dest)
                os.chmod(dest, 0o600)
                copied += 1
            rows.append({"path": rel, "bytes": dest.stat().st_size})
        listing = path.parent / f"{path.stem}.photos.json"
        listing.write_text(json.dumps({"files": rows}, ensure_ascii=False), encoding="utf-8")
        os.chmod(listing, 0o600)
        return listing, {"copied": copied, "files": len(rows)}

    @staticmethod
    def _prune_photos(folder: Path) -> int:
        """남은 사본 목록 어디에도 없는 창고 파일을 지운다 (7벌 동안은 지운 제안서의 사진도
        남는다)."""
        store = folder / "photos"
        if not store.is_dir():
            return 0
        wanted: set[str] = set()
        for listing in folder.glob("*.photos.json"):
            try:
                rows = json.loads(listing.read_text(encoding="utf-8")).get("files") or []
            except (OSError, ValueError, AttributeError):
                return 0  # 목록을 못 읽으면 아무것도 지우지 않는다
            wanted |= {str(r.get("path")) for r in rows if isinstance(r, dict)}
        removed = 0
        for file in sorted(store.rglob("*")):
            if file.is_file() and file.relative_to(store).as_posix() not in wanted:
                file.unlink()
                removed += 1
        return removed

    def _copy_extras(self, path: Path) -> list[Path]:
        """extra_files 를 `<사본 stem>.<원본 부모 폴더>.<파일명>` 으로 복사 (없는 파일은 건너뜀)."""
        out: list[Path] = []
        for src in self.extra_files:
            if not src.is_file():
                continue
            dest = path.parent / f"{path.stem}.{src.parent.name}.{src.name}"
            shutil.copyfile(src, dest)
            os.chmod(dest, 0o600)
            out.append(dest)
        return out


@dataclass(frozen=True)
class RestoreReport:
    """복원 결과 — 경로와 건수만 (제목·본문 없음)."""

    to: Path
    db: Path
    tables: dict[str, int] = field(default_factory=dict)  # 표별 행 수
    runs: dict[str, int] = field(default_factory=dict)  # {"runs", "files", "bytes"}
    photos: dict[str, int] = field(default_factory=dict)  # {"files", "bytes", "missing"}
    notifications: dict[str, int] = field(default_factory=dict)  # {"files", "bytes"} (ADR 0093)
    # 기능 데이터 묶음(ADR 0102): {이름: {"files", "bytes"}} — 그 묶음이 없던 사본이면 비어 있다
    features: dict[str, dict[str, int]] = field(default_factory=dict)
    extras: list[Path] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """run 묶음이 있었고 사진 목록의 파일이 모두 되살아났는지."""
        return bool(self.runs) and not self.photos.get("missing", 0)


class RestoreBackup:
    """사본 하나(`<stem>.sqlite`)와 옆 파일로 빈 폴더에 되살린다 (ADR 0087). 운영 데이터는 건드리지
    않는다 — 대상이 비어 있지 않으면 RestoreRefused.

    대상 폴더 배치 — 운영 저장소와 같은 모양이라
    `RRA_DATA_DIR=<to>/data RRA_RUNS_DIR=<to>/runs` 로 그대로 쓴다:
        <to>/data/rra.sqlite                   DB 사본
        <to>/data/photos/<소유자>/runs/<run>/…  사진 (창고에서 이 사본의 목록만)
        <to>/runs/<소유자>/<run>/…             run 폴더 묶음
        <to>/data/notifications/…              알림 폴더 묶음 (알림함·알림 설정 …, ADR 0093)
        <to>/data/<상대 경로>/…                 기능 데이터 묶음 (오류·건의 접수 등, ADR 0102)
        <to>/extras/<사본 stem 뒤 이름>          그 밖의 기록 파일(양식 원본 등) — 손으로 제자리에
    """

    def __init__(
        self,
        files: BackupRestorePort,
        runs: RunArchivePort,
        notifications: RunArchivePort | None = None,
        feature_archives: Mapping[str, FeatureArchive] | None = None,
    ):
        self.files = files
        self.runs = runs
        # 알림 폴더 묶음을 푸는 쪽 — 없으면(옛 조립) 그 묶음은 extras/ 에 그대로 둔다
        self.notifications = notifications
        # 기능 데이터 묶음을 푸는 쪽 (ADR 0102) — 모르는 이름의 묶음은 extras/ 에 그대로
        self.feature_archives = _checked(feature_archives)

    def __call__(self, copy: str | Path, to: str | Path) -> RestoreReport:
        copy, to = Path(copy), Path(to)
        if copy.suffix != ".sqlite" or not copy.is_file():
            raise FileNotFoundError("backup copy (.sqlite) not found")
        folder, stem = copy.parent, copy.stem
        self.files.prepare(to)
        db = to / "data" / "rra.sqlite"
        self.files.copy_file(copy, db)
        tables = self.files.check_db(db)
        runs: dict[str, int] = {}
        photos: dict[str, int] = {}
        notifications: dict[str, int] = {}
        features: dict[str, dict[str, int]] = {}
        extras: list[Path] = []
        for side in sorted(folder.iterdir(), key=lambda p: p.name):
            kind = sidecar(stem, side.name, self.feature_archives)
            if kind is None or not side.is_file() or side.is_symlink():
                continue
            if kind[0] == "runs":
                runs = self.runs.unpack(side, to / "runs")
            elif kind[0] == "photos":
                photos = self._restore_photos(side, folder / PHOTO_STORE, to / "data" / "photos")
            elif kind[0] == "notifications" and self.notifications is not None:
                unpacked = self.notifications.unpack(side, to / "data" / "notifications")
                notifications = {k: unpacked.get(k, 0) for k in ("files", "bytes")}
            elif kind[0] == "feature":
                feature = self.feature_archives[kind[1]]
                unpacked = feature.archive.unpack(side, to / "data" / feature.rel)
                features[kind[1]] = {k: unpacked.get(k, 0) for k in ("files", "bytes")}
            else:
                dest = to / "extras" / kind[1]
                self.files.copy_file(side, dest)
                extras.append(dest)
        return RestoreReport(
            to=to,
            db=db,
            tables=tables,
            runs=runs,
            photos=photos,
            notifications=notifications,
            features=features,
            extras=extras,
        )

    def _restore_photos(self, listing: Path, store: Path, dest: Path) -> dict[str, int]:
        files = size = missing = 0
        for rel, expected in self.files.read_listing(listing):
            if not safe_relpath(rel):
                raise ArchiveRejected("unsafe_path")
            src = store / rel
            if not src.is_file() or src.is_symlink() or src.stat().st_size != expected:
                missing += 1
                continue
            size += self.files.copy_file(src, dest / rel)
            files += 1
        return {"files": files, "bytes": size, "missing": missing}
