"""백업 따라잡기 포트 계약 (ADR 0129) — 진짜 어댑터와 가짜가 같은 시험을 지난다."""

import gzip
import os
import sqlite3
import sys
from datetime import date, datetime

import pytest

from rra.adapters.backup import BackupFiles, BackupFolder, CommandBackup, FileWatchState
from rra.application.ports import backup_watch as ports
from rra.domain.rules.backup_schedule import WatchState
from tests.fakes_backup import (
    FakeBackupFiles,
    FakeBackupFolder,
    FakeBackupRunner,
    MemoryWatchState,
)

AT = [datetime(2026, 12, 24, 3, 30), datetime(2026, 12, 25, 3, 30)]


def real_folder(tmp_path, ats):
    for at in ats:
        stem = tmp_path / f"rra-{at:%Y%m%d-%H%M%S}"
        conn = sqlite3.connect(f"{stem}.sqlite")
        conn.execute("CREATE TABLE t (x)")
        conn.commit()
        conn.close()
        stem.with_name(f"{stem.name}.runs.tar.gz").write_bytes(gzip.compress(b"x"))
    return BackupFolder(tmp_path, db=tmp_path / "rra.sqlite", files=BackupFiles())


@pytest.mark.parametrize("make", [real_folder, lambda _path, ats: FakeBackupFolder(ats)])
async def test_folder(tmp_path, make):
    empty = make(tmp_path / "none", [])
    assert isinstance(empty, ports.BackupFolderPort) and await empty.copies() == []
    folder = make(tmp_path, AT)
    rows = await folder.copies()
    assert sorted((r.name, r.at, r.whole) for r in rows) == [
        (f"rra-{at:%Y%m%d-%H%M%S}.sqlite", at, True) for at in AT
    ]
    free, size = await folder.space()
    assert free > 0 and size > 0


def real_runner(result):
    code = {"ok": "pass", "busy": f"raise SystemExit({ports.BUSY_EXIT})"}.get(
        result, "raise SystemExit(1)" if result == "failed" else "import time; time.sleep(60)"
    )
    return CommandBackup([sys.executable, "-c", code], env=dict(os.environ))


@pytest.mark.parametrize("make", [real_runner, FakeBackupRunner])
@pytest.mark.parametrize("result", ["ok", "busy", "failed", "timeout"])
async def test_runner(make, result):
    runner = make(result)
    assert isinstance(runner, ports.BackupRunnerPort)
    assert await runner.run(0.3 if result == "timeout" else 30) == result


@pytest.mark.parametrize(
    "make", [lambda path: FileWatchState(path / "w" / "s.json"), lambda _path: MemoryWatchState()]
)
def test_state(tmp_path, make):
    store = make(tmp_path)
    assert isinstance(store, ports.WatchStatePort) and store.load() == WatchState()
    state = WatchState(seen=AT[0], missed=[date(2026, 12, 25)], tried_at=AT[1])
    store.save(state)
    assert store.load() == state
    store.save(WatchState(seen=AT[1]))
    assert store.load() == WatchState(seen=AT[1])


def real_files():
    return BackupFiles(), BackupFiles()


def fake_files():
    held = set()
    return FakeBackupFiles(held), FakeBackupFiles(held)


@pytest.mark.parametrize("make", [real_files, fake_files])
def test_files(tmp_path, make):
    one, two = make()
    folder = tmp_path / "bk"
    assert isinstance(one, ports.BackupFilesPort)
    assert one.acquire(folder) and not two.acquire(folder)
    path = folder / "rra-20261225-033000.sqlite"
    side = folder / "rra-20261225-033000.photos.json"

    part = one.start(path)
    part.write_bytes(b"db")
    side.write_bytes(b"x")
    assert not path.exists() and not list(folder.glob("rra-*.sqlite"))
    one.discard(path)
    assert not part.exists() and not side.exists()

    part = one.start(path)
    part.write_bytes(b"db")
    side.write_bytes(b"x")
    one.publish(part, path, [side])
    assert path.read_bytes() == b"db" and side.exists() and not part.exists()
    with pytest.raises(FileExistsError):
        one.start(path)
    one.discard(path)  # 제 이름을 얻은 사본은 지우지 않는다
    assert path.exists() and side.exists()

    # 끊긴 백업의 조각은 다음에 잡을 때 치운다
    lost = folder / "rra-20261226-033000.sqlite"
    one.start(lost).write_bytes(b"d")
    (folder / "rra-20261226-033000.photos.json").write_bytes(b"x")
    one.release()
    assert two.acquire(folder)
    assert not [p for p in folder.iterdir() if "20261226" in p.name]
    assert path.exists() and side.exists()
    two.release()

    named = tmp_path / "snap.sqlite"
    (tmp_path / "snap.txt").write_bytes(b"x")
    one.start(named).write_bytes(b"d")
    one.discard(named)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bk", "snap.txt"]
    path.write_bytes(b"")
    assert not one.is_whole(path)
