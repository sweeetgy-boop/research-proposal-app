"""run 폴더 백업·복원 (ADR 0087) — 사본 하나로 DB·run 기록·사진을 같은 시점으로 되살린다.

임베딩·실제 데이터 없이: DB 는 tmp 의 작은 SQLite, 사진은 가짜 저장소, run 폴더는 tmp.
"""

import json
import sqlite3
import stat
from datetime import datetime
from pathlib import Path

import pytest

from rra.adapters.backup import BackupShelf
from rra.adapters.persistence.restore import FileBackupRestore
from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports import ArchiveRejected, BackupRestorePort, RestoreRefused
from rra.application.usecases.maintain_db import BackupDatabase, RestoreBackup

PHOTO_ID = "a" * 32


class SqliteMaintenance:
    """DB 사본 = 행 3개짜리 작은 SQLite."""

    async def reindex(self):
        return {}

    async def backup(self, out):
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(out)
        conn.execute("CREATE TABLE documents (id TEXT)")
        conn.executemany("INSERT INTO documents VALUES (?)", [("d1",), ("d2",), ("d3",)])
        conn.commit()
        conn.close()
        return out


class FakePhotos:
    def __init__(self, root: Path):
        self.root = root

    def backup_files(self):
        return [(p.relative_to(self.root).as_posix(), p) for p in sorted(self.root.rglob("*.jpg"))]


def _world(tmp_path: Path) -> tuple[Path, Path]:
    """run 하나(사진 묶음 1개) + 그 사진 파일."""
    runs = tmp_path / "live" / "runs"
    run = runs / "local" / "r1"
    (run / "versions").mkdir(parents=True)
    group = {"photos": [{"n": 1, "photo_ids": [PHOTO_ID], "caption": "현황"}]}
    (run / "request.json").write_text(json.dumps(group))
    (run / "versions" / "draft_v2.json").write_text(json.dumps(group))
    (run / ".lock").write_text("")
    photos = tmp_path / "live" / "data" / "photos"
    folder = photos / "local" / "runs" / "r1"
    folder.mkdir(parents=True)
    (folder / f"{PHOTO_ID}.jpg").write_bytes(b"\xff\xd8jpeg-bytes")
    return runs, photos


def _backup(tmp_path, runs, photos, ticks):
    return BackupDatabase(
        SqliteMaintenance(),
        clock=lambda: next(ticks),
        photos=FakePhotos(photos),
        runs=TarRunArchive(runs),
        shelf=BackupShelf(),
    )


def test_restore_adapter_satisfies_port():
    assert isinstance(FileBackupRestore(), BackupRestorePort)


async def test_backup_includes_runs_archive_next_to_the_copy(tmp_path):
    runs, photos = _world(tmp_path)
    ticks = iter([datetime(2026, 12, 15, 3, 30)])
    report = await _backup(tmp_path, runs, photos, ticks)(tmp_path / "bk", keep=7)
    archive = tmp_path / "bk" / "rra-20261215-033000.runs.tar.gz"
    assert archive in report.extras and archive.is_file()
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    assert report.runs["runs"] == 1 and report.runs["files"] == 2
    assert report.runs["skipped"] == 1  # .lock


async def test_pruning_removes_old_run_archives_with_their_copy(tmp_path):
    runs, photos = _world(tmp_path)
    ticks = iter(datetime(2026, 12, d, 3, 30) for d in range(1, 11))
    backup = _backup(tmp_path, runs, photos, ticks)
    for _ in range(10):
        report = await backup(tmp_path / "bk", keep=7)
    archives = sorted(p.name for p in (tmp_path / "bk").glob("*.runs.tar.gz"))
    assert len(archives) == 7 and archives[0] == "rra-20261204-033000.runs.tar.gz"
    assert len(list((tmp_path / "bk").glob("*.sqlite"))) == 7
    assert [p.name for p in report.removed] == ["rra-20261203-033000.sqlite"]


async def test_restore_reproduces_db_runs_and_photos_from_one_copy(tmp_path):
    runs, photos = _world(tmp_path)
    ticks = iter([datetime(2026, 12, 15, 3, 30)])
    report = await _backup(tmp_path, runs, photos, ticks)(tmp_path / "bk", keep=7)

    # 백업 뒤 살아 있는 쪽이 바뀌어도 사본은 그 시점 그대로
    (runs / "local" / "r1" / "request.json").write_text("{}")

    to = tmp_path / "restored"
    restore = RestoreBackup(FileBackupRestore(), TarRunArchive(to / "runs"))
    got = restore(report.path, to)
    assert got.complete
    assert got.tables == {"documents": 3}
    assert got.runs == {"runs": 1, "files": 2, "bytes": got.runs["bytes"]}
    assert got.photos == {
        "files": 1,
        "bytes": 12,
        "missing": 0,
        "short": 0,
        "larger": 0,
        "damaged": 0,
    }

    # run 기록이 가리키는 사진이 제자리에 있다
    request = json.loads((to / "runs/local/r1/request.json").read_text())
    ids = [pid for g in request["photos"] for pid in g["photo_ids"]]
    for pid in ids:
        restored = to / "data/photos/local/runs/r1" / f"{pid}.jpg"
        assert restored.read_bytes() == b"\xff\xd8jpeg-bytes"
        assert stat.S_IMODE(restored.stat().st_mode) == 0o600
    assert not (to / "runs/local/r1/.lock").exists()
    assert stat.S_IMODE((to / "data" / "rra.sqlite").stat().st_mode) == 0o600
    # 운영 쪽은 그대로
    assert (runs / "local" / "r1" / "request.json").read_text() == "{}"


async def test_restore_refuses_non_empty_target_and_never_overwrites(tmp_path):
    runs, photos = _world(tmp_path)
    ticks = iter([datetime(2026, 12, 15, 3, 30)])
    report = await _backup(tmp_path, runs, photos, ticks)(tmp_path / "bk", keep=7)
    to = tmp_path / "busy"
    to.mkdir()
    (to / "keep.txt").write_text("live")
    restore = RestoreBackup(FileBackupRestore(), TarRunArchive(to / "runs"))
    with pytest.raises(RestoreRefused):
        restore(report.path, to)
    assert sorted(p.name for p in to.iterdir()) == ["keep.txt"]


async def test_restore_reports_missing_photo_and_rejects_unsafe_listing(tmp_path):
    runs, photos = _world(tmp_path)
    ticks = iter([datetime(2026, 12, 15, 3, 30), datetime(2026, 12, 15, 3, 31)])
    backup = _backup(tmp_path, runs, photos, ticks)
    report = await backup(tmp_path / "bk", keep=0)
    for f in (tmp_path / "bk" / "photos").rglob("*.jpg"):
        f.unlink()  # 창고에서 사진이 사라졌다
    to = tmp_path / "r1"
    got = RestoreBackup(FileBackupRestore(), TarRunArchive(to / "runs"))(report.path, to)
    assert got.photos["missing"] == 1 and not got.complete

    report2 = await backup(tmp_path / "bk", keep=0)
    listing = tmp_path / "bk" / f"{report2.path.stem}.photos.json"
    listing.write_text(json.dumps({"files": [{"path": "../../escape.jpg", "bytes": 1}]}))
    to = tmp_path / "r2"
    with pytest.raises(ArchiveRejected) as err:
        RestoreBackup(FileBackupRestore(), TarRunArchive(to / "runs"))(report2.path, to)
    assert err.value.code == "unsafe_path"


async def test_old_copy_without_runs_archive_is_restored_but_not_complete(tmp_path):
    runs, photos = _world(tmp_path)
    old = BackupDatabase(
        SqliteMaintenance(), clock=lambda: datetime(2026, 12, 1, 3, 30), shelf=BackupShelf()
    )
    report = await old(tmp_path / "bk", keep=7)
    to = tmp_path / "restored"
    got = RestoreBackup(FileBackupRestore(), TarRunArchive(to / "runs"))(report.path, to)
    assert got.tables == {"documents": 3} and got.runs == {} and not got.complete


def test_restore_missing_copy_is_file_not_found(tmp_path):
    to = tmp_path / "restored"
    with pytest.raises(FileNotFoundError):
        RestoreBackup(FileBackupRestore(), TarRunArchive(to))(tmp_path / "none.sqlite", to)
    assert not to.exists()


def test_check_db_rejects_corrupt_file(tmp_path):
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"garbage" * 100)
    with pytest.raises(ArchiveRejected):
        FileBackupRestore().check_db(bad)
