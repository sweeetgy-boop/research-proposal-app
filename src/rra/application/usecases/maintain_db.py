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

`files`(BackupFilesPort, ADR 0129)를 주면 한 폴더에 백업은 한 번에 하나만 돌고, DB 사본은 옆 파일
까지 다 된 맨 끝에 `.sqlite` 이름을 얻으며, 보관 수 정리는 잘못된 사본부터 지운다. 방금 만든
사본이 온전하지 않으면(원본 자료 손상) 온전한 옛 사본은 하나도 지우지 않는다.

여기에는 차례와 판단만 있다(ADR 0139) — 파일 일은 `BackupShelfPort`(백업)·`BackupRestorePort`(복원),
이름과 보관 규칙은 `domain/rules/backup_archive`·`backup_schedule`, 시각은 조립이 넣는 `clock`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from typing import Any

from rra.application.ports.backup_watch import BackupBusy, BackupFilesPort
from rra.application.ports.clock import Clock
from rra.application.ports.maintenance import (
    ArchiveRejected,
    BackupRestorePort,
    BackupShelfPort,
    DatabaseMaintenancePort,
    RunArchivePort,
)
from rra.application.ports.photos import PhotoStorePort
from rra.domain.rules.backup_archive import (
    PHOTO_STORE,
    copy_family,
    copy_file,
    extra_file,
    feature_archive_file,
    inside_store,
    listing_file,
    notifications_file,
    photo_labels,
    photo_record,
    record_beside,
    restorable,
    runs_file,
    safe_relpath,
    sidecar,
    stray_photos,
    valid_feature_archive,
)
from rra.domain.rules.backup_schedule import to_remove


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
    # 기록과 맞지 않는 사진 — 명령 출력용 이름(제안서 번호·사진 번호)
    doubtful: list[str] = field(default_factory=list)
    whole: bool = True  # 방금 만든 사본이 온전한가 (files 가 있고 날짜 이름일 때만 본다)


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
        shelf: BackupShelfPort,
        clock: Clock,  # 서버의 벽시계 (시간대 없음) — 사본 이름의 시각
        extra_files: Sequence[Path] = (),
        photos: PhotoStorePort | None = None,
        before: Callable[[], object] | None = None,
        runs: RunArchivePort | None = None,
        notifications: RunArchivePort | None = None,
        feature_archives: Mapping[str, FeatureArchive] | None = None,
        files: BackupFilesPort | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.db = db
        self.shelf = shelf  # 사본 옆 파일·사진 창고·보관 정리 (ADR 0139)
        self.files = files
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
        self, out: str | Path, *, keep: int = 7, stem: str = "rra", wait_seconds: float = 600
    ) -> BackupReport:
        """같은 폴더에 다른 백업이 돌고 있으면 wait_seconds 까지 기다리고, 넘으면 BackupBusy."""
        target = Path(out)
        named = target.suffix == ".sqlite"
        # 사람이 정한 이름은 회전도 조각 치우기도 없다. 날짜 꼴 이름은 정기 사본과 같은 무리다
        if self.files is None or (named and copy_family(target.name) is None):
            return await self._safely(target, keep=keep, stem=stem)
        folder = target.parent if named else target
        waited = 0.0
        while not self.files.acquire(folder):
            if waited >= wait_seconds:
                raise BackupBusy
            await self._sleep(1)
            waited += 1
        try:
            return await self._safely(target, keep=keep, stem=stem)
        finally:
            self.files.release()

    async def _safely(self, target: Path, *, keep: int, stem: str) -> BackupReport:
        if target.suffix != ".sqlite":
            target = target / copy_file(stem, self.clock())
        if self.files is None:
            return await self._run(target, target, keep=keep)
        part = self.files.start(target)
        try:
            return await self._run(target, part, keep=keep)
        except BaseException:
            self.files.discard(target)
            raise

    async def _run(self, path: Path, part: Path, *, keep: int) -> BackupReport:
        """part 는 DB 사본을 먼저 만드는 이름 — 옆 파일까지 되면 path 가 된다."""
        if self.before is not None:
            self.before()
        made = await self.db.backup(part)
        if self.files is None:
            path = made
        extras = self._copy_extras(path)
        photos: dict[str, int] = {}
        doubtful: list[str] = []
        if self.photos is not None:
            listing, photos, doubtful = self._copy_photos(path, self.photos)
            extras.append(listing)
        runs: dict[str, int] = {}
        if self.runs is not None:
            archive = path.parent / runs_file(path.stem)
            runs = self.runs.pack(archive)
            extras.append(archive)
        notifications: dict[str, int] = {}
        if self.notifications is not None:
            archive = path.parent / notifications_file(path.stem)
            packed = self.notifications.pack(archive)
            notifications = {k: packed.get(k, 0) for k in ("files", "bytes", "skipped")}
            extras.append(archive)
        features: dict[str, dict[str, int]] = {}
        for name, feature in self.feature_archives.items():
            archive = path.parent / feature_archive_file(path.stem, name)
            packed = feature.archive.pack(archive)
            features[name] = {k: packed.get(k, 0) for k in ("files", "bytes", "skipped")}
            extras.append(archive)
        if self.files is not None:
            self.files.publish(made, path, extras)
        if self.photos is not None:
            self.shelf.note_doubtful(path.parent, len(doubtful))
        report = BackupReport(
            path=path,
            extras=extras,
            photos=photos,
            runs=runs,
            notifications=notifications,
            features=features,
            doubtful=doubtful,
        )
        stem = copy_family(path.name)
        if stem is None or keep <= 0:
            return report
        family = sorted(
            (p for p in self.shelf.copies(path.parent, stem) if copy_family(p.name)),
            key=lambda p: p.name,
        )
        whole = self.files.is_whole if self.files is not None else (lambda _path: True)
        judged = [(p.name, whole(p)) for p in family]
        names = to_remove(judged, keep, current=path.name)
        removed = [p for p in family if p.name in names]
        for old in removed:
            self.shelf.remove_copy(old)
        if self.photos is not None and removed:
            photos["pruned"] = self._prune_photos(path.parent)
        return replace(
            report,
            whole=(path.name, False) not in judged,
            kept=[p for p in family if p not in removed],
            removed=removed,
        )

    def _copy_photos(
        self, path: Path, photos: PhotoStorePort
    ) -> tuple[Path, dict[str, int], list[str]]:
        """제안서 사진 파일을 창고(사본 폴더의 photos/)에 같은 상대 경로로, 없거나 끊긴 것만
        복사하고 이 사본의 목록(상대 경로·크기)을 남긴다. 사진 파일은 바뀌지 않으므로 날마다
        통째로 복사하지 않는다."""
        store = path.parent / PHOTO_STORE
        self.shelf.open_store(store)
        rows: list[tuple[str, int]] = []
        copied, wrong = 0, []
        for rel, src in photos.backup_files():
            if not inside_store(rel):
                continue
            kept = self.shelf.add_photo(store, rel, src)
            copied += kept.copied
            wrong += [rel] if kept.doubtful else []
            rows.append((rel, kept.bytes))
        listing = path.parent / listing_file(path.stem)
        self.shelf.write_listing(listing, rows)
        count = {"copied": copied, "files": len(rows)}
        doubtful = photo_labels(wrong)
        return listing, count | ({"doubtful": len(doubtful)} if doubtful else {}), doubtful

    def _prune_photos(self, folder: Path) -> int:
        """남은 사본 목록 어디에도 없는 창고 파일을 지운다 (7벌 동안은 지운 제안서의 사진도
        남는다)."""
        store = folder / PHOTO_STORE
        if not self.shelf.has_store(store):
            return 0
        listed = self.shelf.listed_photos(folder)
        if listed is None:
            return 0  # 목록을 못 읽으면 아무것도 지우지 않는다
        stray = stray_photos(self.shelf.stored_photos(store), listed)
        return sum(self.shelf.remove_photo(store, rel) for rel in stray)

    def _copy_extras(self, path: Path) -> list[Path]:
        """extra_files 를 `<사본 stem>.<원본 부모 폴더>.<파일명>` 으로 복사 (없는 파일은 건너뜀)."""
        out: list[Path] = []
        for src in self.extra_files:
            dest = path.parent / extra_file(path.stem, src.parent.name, src.name)
            if self.shelf.add_file(src, dest):
                out.append(dest)
        return out


@dataclass(frozen=True)
class RestoreReport:
    """복원 결과 — 경로와 건수만 (제목·본문 없음)."""

    to: Path
    db: Path
    tables: dict[str, int] = field(default_factory=dict)  # 표별 행 수
    runs: dict[str, int] = field(default_factory=dict)  # {"runs", "files", "bytes"}
    photos: dict[str, int] = field(default_factory=dict)  # files·bytes·missing·short·larger·damaged
    # 되살리지 못했거나 상한 사진 {상태: 명령 출력용 이름} — short·damaged
    bad_photos: dict[str, list[str]] = field(default_factory=dict)
    notifications: dict[str, int] = field(default_factory=dict)  # {"files", "bytes"} (ADR 0093)
    # 기능 데이터 묶음(ADR 0102): {이름: {"files", "bytes"}} — 그 묶음이 없던 사본이면 비어 있다
    features: dict[str, dict[str, int]] = field(default_factory=dict)
    extras: list[Path] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        """run 묶음이 있었고 사진 목록의 파일이 모두 온전히 되살아났는지."""
        lost = sum(self.photos.get(state, 0) for state in ("missing", "short", "damaged"))
        return bool(self.runs) and not lost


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
        if copy.suffix != ".sqlite" or not self.files.has_file(copy):
            raise FileNotFoundError("backup copy (.sqlite) not found")
        folder, stem = copy.parent, copy.stem
        self.files.prepare(to)
        db = to / "data" / "rra.sqlite"
        self.files.copy_file(copy, db)
        tables = self.files.check_db(db)
        runs: dict[str, int] = {}
        photos: dict[str, int] = {}
        bad: dict[str, list[str]] = {}
        notifications: dict[str, int] = {}
        features: dict[str, dict[str, int]] = {}
        extras: list[Path] = []
        for name in self.files.names(folder):
            side = folder / name
            kind = sidecar(stem, name, self.feature_archives)
            if kind is None or self.files.size_of(side) is None:
                continue
            if kind[0] == "runs":
                runs = self.runs.unpack(side, to / "runs")
            elif kind[0] == "photos":
                store, dest = folder / PHOTO_STORE, to / "data" / "photos"
                photos, bad = self._restore_photos(side, store, dest)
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
            bad_photos=bad,
            notifications=notifications,
            features=features,
            extras=extras,
        )

    def _restore_photos(
        self, listing: Path, store: Path, dest: Path
    ) -> tuple[dict[str, int], dict[str, list[str]]]:
        size = 0
        bad: dict[str, list[str]] = {"short": [], "damaged": []}
        count = {"ok": 0, "missing": 0, "short": 0, "larger": 0, "damaged": 0}
        for rel, expected in self.files.read_listing(listing):
            if not safe_relpath(rel):
                raise ArchiveRejected("unsafe_path")
            src = store / rel
            beside = record_beside(rel)
            record = photo_record(self.files.read_record(store / beside)) if beside else None
            state = restorable(
                self.files.size_of(src), expected, record, partial(self.files.sha256_of, src)
            )
            count[state] += 1
            if state in bad:
                bad[state].append(rel)
            if state in ("ok", "larger", "damaged"):
                size += self.files.copy_file(src, dest / rel)
        files = count.pop("ok") + count["larger"] + count["damaged"]
        names = {state: photo_labels(rels) for state, rels in bad.items() if rels}
        return {"files": files, "bytes": size, **count}, names
