"""백업 폴더 읽기·잠금·명령·상태 파일 (ADR 0129) — 임시 폴더의 실제 SQLite·실제 프로세스."""

import asyncio
import contextlib
import gzip
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime

from rra.adapters.backup import (
    BackupFiles,
    BackupFolder,
    CommandBackup,
    FileWatchState,
    is_whole_copy,
)
from rra.domain.rules.backup_schedule import WatchState


def make_copy(folder, stamp, *, runs=True):
    folder.mkdir(exist_ok=True)
    path = folder / f"rra-{stamp}.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE documents (id TEXT)")
    conn.executemany("INSERT INTO documents VALUES (?)", [(f"d{i}" * 50,) for i in range(500)])
    conn.commit()
    conn.close()
    if runs:
        (folder / f"rra-{stamp}.runs.tar.gz").write_bytes(gzip.compress(os.urandom(5000)))
    return path


async def test_copies_are_judged_by_content(tmp_path):
    bk = tmp_path / "bk"
    folder = BackupFolder(bk, db=tmp_path / "rra.sqlite", files=BackupFiles())
    assert await folder.copies() == []
    make_copy(bk, "20261220-033000")
    make_copy(bk, "20261221-033000").write_bytes(b"")  # 0바이트
    cut = make_copy(bk, "20261222-033000")  # 쓰다 만 것
    cut.write_bytes(cut.read_bytes()[:-4096])
    make_copy(bk, "20261223-033000", runs=False)  # 제안서 폴더 묶음 없음
    hollow = make_copy(bk, "20261224-033000")  # 크기는 맞고 속이 빈 것 (정전)
    size = hollow.stat().st_size
    hollow.write_bytes(hollow.read_bytes()[:4096] + bytes(size - 4096))
    make_copy(bk, "20261225-033000")
    torn = bk / "rra-20261225-033000.runs.tar.gz"
    torn.write_bytes(torn.read_bytes()[:-20])  # 묶음이 잘렸다
    make_copy(bk, "20261399-033000")  # 없는 날짜
    (bk / "dbonly-20261226-033000.sqlite").write_bytes(b"x")
    (bk / ".rra-20261226-033000.sqlite.part").write_bytes(b"x")
    os.symlink(bk / "rra-20261220-033000.sqlite", bk / "rra-20261227-033000.sqlite")
    rows = await folder.copies()
    assert [(r.at.day, r.whole) for r in rows] == [
        (25, False),
        (24, False),
        (23, False),
        (22, False),
        (21, False),
        (20, True),
    ]
    assert rows[-1].at == datetime(2026, 12, 20, 3, 30)
    assert is_whole_copy(hollow)  # 빠른 검사만으로는 모른다
    empty = make_copy(tmp_path / "other", "20261220-033000")
    assert is_whole_copy(empty)
    empty.with_name("rra-20261220-033000.runs.tar.gz").write_bytes(b"")
    assert not is_whole_copy(empty)
    assert await folder.copies() == rows


async def test_space_counts_the_whole_set(tmp_path):
    db = tmp_path / "rra.sqlite"
    db.write_bytes(b"x" * 10)
    folder = BackupFolder(tmp_path / "none" / "bk", db=db, files=BackupFiles())
    free, size = await folder.space()
    assert free > 0 and size == 10
    copy = make_copy(tmp_path / "bk", "20261220-033000")
    _, size = await BackupFolder(tmp_path / "bk", db=db, files=BackupFiles()).space()
    assert size > copy.stat().st_size + 5000


def test_lock_is_held_between_processes_and_freed_on_death(tmp_path):
    code = (
        "import sys,time;from pathlib import Path;from rra.adapters.backup import BackupFiles;"
        "lock=BackupFiles();print(lock.acquire(Path(sys.argv[1])),flush=True);"
        "time.sleep(60)"
    )
    args = [sys.executable, "-c", code, str(tmp_path)]
    child = subprocess.Popen(args, stdout=subprocess.PIPE)  # noqa: S603
    try:
        assert child.stdout.readline().strip() == b"True"
        lock = BackupFiles()
        assert not lock.acquire(tmp_path)
    finally:
        child.kill()
        child.wait()
        child.stdout.close()
    assert lock.acquire(tmp_path)
    assert not BackupFiles().acquire(tmp_path)
    lock.release()
    assert BackupFiles().acquire(tmp_path)


async def test_command_results(tmp_path):
    def cmd(code):
        return CommandBackup([sys.executable, "-c", code], env=dict(os.environ))

    assert await cmd("pass").run(30) == "ok"
    assert await cmd("raise SystemExit(75)").run(30) == "busy"
    assert await cmd("raise SystemExit(1)").run(30) == "failed"
    assert await CommandBackup([str(tmp_path / "none")], env={}).run(5) == "failed"
    began = time.monotonic()
    assert await cmd("import time; time.sleep(60)").run(0.3) == "timeout"
    assert time.monotonic() - began < 20


def test_state_file_round_trip_and_garbage(tmp_path):
    store = FileWatchState(tmp_path / "watch" / "state.json")
    assert store.load() == WatchState()
    state = WatchState(seen=datetime(2026, 12, 24, 3, 30), missed=["2026-12-25"])
    store.save(state)
    assert store.load() == state
    assert store.path.stat().st_mode & 0o777 == 0o600
    store.path.write_text('{"seen": 3')
    assert store.load() == WatchState()
    store.path.write_text('{"later_field": 1}')
    assert store.load() == WatchState()


async def test_space_first_sweeps_what_a_killed_backup_left(tmp_path):
    bk = tmp_path / "bk"
    make_copy(bk, "20261220-033000")
    part = bk / ".rra-20261221-033000.sqlite.part"
    part.write_bytes(b"x")
    other = BackupFiles()
    folder = BackupFolder(bk, db=tmp_path / "rra.sqlite", files=BackupFiles())
    assert other.acquire(bk)
    part.write_bytes(b"x")
    await folder.space()
    assert part.exists()  # 돌고 있는 백업의 것이다
    other.release()
    await folder.space()
    assert not part.exists() and other.acquire(bk)


async def test_cancelled_command_leaves_no_child(tmp_path):
    mark = tmp_path / "pid"
    code = (
        "import os,sys,time;from pathlib import Path;p=Path(sys.argv[1]);"
        "t=p.with_suffix('.t');t.write_text(str(os.getpid()));t.rename(p);time.sleep(60)"
    )
    run = CommandBackup([sys.executable, "-c", code, str(mark)], env=dict(os.environ)).run(50)
    task = asyncio.create_task(run)
    for _ in range(2000):
        if mark.exists():
            break
        await asyncio.sleep(0.01)
    pid = int(mark.read_text())
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    alive = True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        alive = False
    assert not alive


def test_whole_means_readable_to_the_end(tmp_path):
    hollow = make_copy(tmp_path / "bk", "20261224-033000")
    assert BackupFiles().is_whole(hollow)
    size = hollow.stat().st_size
    hollow.write_bytes(hollow.read_bytes()[:4096] + bytes(size - 4096))
    assert is_whole_copy(hollow) and not BackupFiles().is_whole(hollow)
