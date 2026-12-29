"""백업이 도중에 끊겨도 반쪽 사본이 제 이름으로 남지 않는다 · 한 번에 하나 · 회전 (ADR 0129)."""

from datetime import datetime, timedelta

import pytest

from rra.adapters import system
from rra.adapters.backup import BackupFiles, BackupShelf
from rra.application.ports.backup_watch import BackupBusy
from rra.application.usecases.maintain_db import BackupDatabase
from tests.application.test_maintain_db import FakeMaintenance
from tests.fakes_backup import FakeBackupFiles


class Runs:
    def __init__(self, folder=None, fail=False):
        self.folder, self.fail = folder, fail

    def pack(self, dest):
        dest.write_bytes(b"\x1f\x8b")
        assert not list(dest.parent.glob("rra-*.sqlite"))  # 아직 제 이름이 아니다
        if self.fail:
            raise OSError("full")
        return {"runs": 1, "files": 1, "bytes": 2, "skipped": 0}


async def test_copy_gets_its_name_last(tmp_path):
    report = await BackupDatabase(
        FakeMaintenance(),
        files=FakeBackupFiles(),
        runs=Runs(),
        shelf=BackupShelf(),
        clock=system.local_now,
    )(tmp_path)
    assert report.path.read_bytes() == b"sqlite"
    assert not list(tmp_path.glob(".*part*"))


async def test_failure_leaves_nothing_behind(tmp_path):
    (tmp_path / "keep.txt").write_text("x")
    with pytest.raises(OSError):
        await BackupDatabase(
            FakeMaintenance(),
            files=FakeBackupFiles(),
            runs=Runs(fail=True),
            shelf=BackupShelf(),
            clock=system.local_now,
        )(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["keep.txt"]


async def test_failed_named_copy_does_not_touch_files_with_a_similar_name(tmp_path):
    (tmp_path / "snap.txt").write_text("x")
    with pytest.raises(OSError):
        await BackupDatabase(
            FakeMaintenance(),
            files=FakeBackupFiles(),
            runs=Runs(fail=True),
            shelf=BackupShelf(),
            clock=system.local_now,
        )(tmp_path / "snap.sqlite")
    assert (tmp_path / "snap.txt").exists() and not (tmp_path / "snap.sqlite").exists()


async def test_existing_copy_is_never_overwritten(tmp_path):
    (tmp_path / "snap.sqlite").write_bytes(b"old")
    with pytest.raises(FileExistsError):
        await BackupDatabase(
            FakeMaintenance(), files=FakeBackupFiles(), shelf=BackupShelf(), clock=system.local_now
        )(tmp_path / "snap.sqlite")
    assert (tmp_path / "snap.sqlite").read_bytes() == b"old"


async def test_next_backup_sweeps_the_pieces_of_a_killed_one(tmp_path):
    for name in (
        ".rra-20261225-090000.sqlite.part",
        ".rra-20261225-090000.sqlite.part-journal",
        ".rra-20261225-090000.runs.tar.gz.ab12.tmp",
        "rra-20261225-090000.photos.json",
    ):
        (tmp_path / name).write_bytes(b"x")
    whole = ["rra-20261224-033000.sqlite", "rra-20261224-033000.photos.json", "memo.part"]
    for name in whole:
        (tmp_path / name).write_bytes(b"x")
    await BackupDatabase(
        FakeMaintenance(), files=BackupFiles(), shelf=BackupShelf(), clock=system.local_now
    )(tmp_path)
    left = {p.name for p in tmp_path.iterdir()}
    assert set(whole) <= left and not any("20261225" in name for name in left)


async def test_one_backup_at_a_time_in_a_folder(tmp_path):
    held = set()
    other = FakeBackupFiles(held)
    assert other.acquire(tmp_path)
    naps = []

    async def sleep(seconds):
        naps.append(seconds)
        if len(naps) == 3:
            other.release()

    backup = BackupDatabase(
        FakeMaintenance(),
        files=FakeBackupFiles(held),
        sleep=sleep,
        shelf=BackupShelf(),
        clock=system.local_now,
    )
    with pytest.raises(BackupBusy):
        await backup(tmp_path, wait_seconds=0)
    with pytest.raises(BackupBusy):
        await backup(tmp_path, wait_seconds=2)
    assert not list(tmp_path.glob("rra-*"))
    naps.clear()
    assert (await backup(tmp_path, wait_seconds=60)).path.exists() and len(naps) == 3
    assert other.acquire(tmp_path)  # 끝나면 풀린다


async def test_rotation_keeps_whole_copies_over_broken_ones(tmp_path):
    for day, body in ((20, b"good"), (21, b"good"), (22, b"bad"), (23, b"good")):
        (tmp_path / f"rra-202612{day}-033000.sqlite").write_bytes(body)
        (tmp_path / f"rra-202612{day}-033000.runs.tar.gz").write_bytes(b"x")
    backup = BackupDatabase(
        FakeMaintenance(), files=FakeBackupFiles(), shelf=BackupShelf(), clock=system.local_now
    )
    report = await backup(tmp_path, keep=4)
    assert [p.name for p in report.removed] == ["rra-20261222-033000.sqlite"]
    assert not list(tmp_path.glob("rra-20261222*")) and len(report.kept) == 4


async def test_dated_name_given_by_hand_shares_the_lock(tmp_path):
    held = set()
    other = FakeBackupFiles(held)
    assert other.acquire(tmp_path)
    backup = BackupDatabase(
        FakeMaintenance(), files=FakeBackupFiles(held), shelf=BackupShelf(), clock=system.local_now
    )
    with pytest.raises(BackupBusy):
        await backup(tmp_path / "rra-20261225-033000.sqlite", wait_seconds=0)
    await backup(tmp_path / "snap.sqlite", wait_seconds=0)  # 다른 이름은 회전도 잠금도 없다
    other.release()
    await backup(tmp_path / "rra-20261225-033000.sqlite", wait_seconds=0)
    assert other.acquire(tmp_path)


async def test_damaged_source_never_eats_the_whole_copies_and_recovers(tmp_path):
    good = [f"rra-202612{day}-033000.sqlite" for day in range(11, 18)]
    for name in good:
        (tmp_path / name).write_bytes(b"good")
    db = FakeMaintenance()
    now = datetime(2026, 12, 18, 3, 30)

    def clock():
        nonlocal now
        now += timedelta(hours=1)
        return now

    backup = BackupDatabase(db, files=FakeBackupFiles(), clock=clock, shelf=BackupShelf())
    db.body = b"bad"
    for _ in range(10):
        report = await backup(tmp_path, keep=7)
        assert not report.whole and report.path.exists()  # 사본은 남긴다
        names = sorted(p.name for p in tmp_path.glob("rra-*.sqlite"))
        assert names[:7] == good and len(names) == 8
    db.body = b"good"
    report = await backup(tmp_path, keep=7)
    left = sorted(tmp_path.glob("rra-*.sqlite"))
    assert report.whole and len(left) == 7 and all(p.read_bytes() == b"good" for p in left)
