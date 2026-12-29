"""알림 폴더 백업·복원 (ADR 0093, 묶음은 ADR 0087 방식) — 알림함·알림 설정이 복원 뒤 비지 않는다.

DB 는 tmp 의 작은 SQLite, 알림은 파일 어댑터가 tmp 에 쓴 것. 주소는 지어낸 것이다.
"""

from __future__ import annotations

import stat
import tarfile
from datetime import datetime

import pytest

from rra.adapters.backup import BackupShelf
from rra.adapters.notify import FileAdminInbox, FileInbox, FileJobState
from rra.adapters.persistence.restore import FileBackupRestore
from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports import ArchiveRejected
from rra.application.usecases.maintain_db import BackupDatabase, RestoreBackup
from rra.domain.models.notification import JobRun, MailFailure, Notification, NotifyPrefs
from rra.domain.rules.notify import ADMIN_BOX
from tests.application.test_backup_runs import SqliteMaintenance
from tests.ids import new_notification_id

STAFF = "staff-0123456789ab"
ADDRESS = "fixture-not-a-person-01@korail.com"


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def seed(root):
    """알림함 2건(하나는 읽음)·알림 설정·관리자 알림·메일 실패 기록·하루 일 기록."""
    inbox, admin = FileInbox(root), FileAdminInbox(root)
    first = Notification(
        id=new_notification_id(),
        audience="user",
        user=STAFF,
        kind="deadline",
        title="지어낸 기한 알림",
    )
    second = Notification(
        id=new_notification_id(),
        audience="user",
        user=STAFF,
        kind="share",
        title="지어낸 공유 알림",
    )
    inbox.add(STAFF, first, keep=10)
    inbox.add(STAFF, second, keep=10)
    inbox.mark_read(STAFF, [first.id], "2026-12-19T01:00:00+00:00")
    inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS, mail_off=True))
    admin.add(
        ADMIN_BOX,
        Notification(id=new_notification_id(), audience="admin", kind="feedback", title="건의"),
        keep=10,
    )
    admin.record(
        MailFailure(at="2026-12-19T00:00:00+00:00", audience="user", kind="share", error="tls"),
        keep=10,
    )
    FileJobState(root).save("deadlines", JobRun(date="2026-12-19", status="ok"))
    return first, second


def backup_for(live, runs, ticks):
    return BackupDatabase(
        SqliteMaintenance(),
        clock=lambda: next(ticks),
        runs=TarRunArchive(runs),
        notifications=TarRunArchive(live),
        shelf=BackupShelf(),
    )


def restore_for(live, runs):
    return RestoreBackup(FileBackupRestore(), TarRunArchive(runs), TarRunArchive(live))


async def test_backup_then_restore_brings_back_inbox_prefs_and_admin_box(tmp_path):
    live = tmp_path / "live" / "data" / "notifications"
    runs = tmp_path / "live" / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    (runs / "local" / "r1" / "state.json").write_text("{}")
    first, second = seed(live)
    ticks = iter([datetime(2026, 12, 19, 3, 30)])
    report = await backup_for(live, runs, ticks)(tmp_path / "bk")
    archive = report.path.parent / f"{report.path.stem}.notifications.tar.gz"
    assert archive in report.extras and mode(archive) == 0o600
    assert report.notifications["files"] == 5 and report.notifications["bytes"] > 0
    with tarfile.open(archive) as tar:
        names = sorted(m.name for m in tar if m.isfile())
    assert names == [
        "admin/inbox.jsonl",
        "jobs.json",
        "mail_failures.jsonl",
        f"{STAFF}/inbox.jsonl",
        f"{STAFF}/prefs.json",
    ]  # 잠금 파일(.lock)·임시 파일은 묶지 않는다

    to = tmp_path / "restored"
    restored = restore_for(live, runs)(report.path, to)
    assert restored.complete and restored.notifications["files"] == 5
    assert restored.extras == []  # 알림 묶음은 extras 가 아니라 제자리에 풀린다
    root = to / "data" / "notifications"
    inbox, admin = FileInbox(root), FileAdminInbox(root)
    items = inbox.items(STAFF)
    assert [(n.id, n.title, n.read) for n in items] == [
        (first.id, "지어낸 기한 알림", True),
        (second.id, "지어낸 공유 알림", False),
    ]
    assert inbox.load_prefs(STAFF) == NotifyPrefs(email=ADDRESS, mail_off=True)
    assert [n.title for n in admin.items(ADMIN_BOX)] == ["건의"]
    assert admin.count() == 1 and admin.recent()[0].error == "tls"
    assert FileJobState(root).load()["deadlines"].date == "2026-12-19"
    # 권한 — 폴더 700·파일 600
    assert mode(root) == 0o700 and mode(root / STAFF) == 0o700 and mode(root / "admin") == 0o700
    files = [p for p in root.rglob("*") if p.is_file()]
    assert len(files) == 5 and all(mode(p) == 0o600 for p in files)
    # 되살린 폴더에서 그대로 이어 쓴다
    inbox.add(
        STAFF,
        Notification(
            id=new_notification_id(), audience="user", user=STAFF, kind="system", title="새 알림"
        ),
        keep=10,
    )
    assert len(inbox.items(STAFF)) == 3


async def test_old_copies_and_their_notification_archives_are_pruned_together(tmp_path):
    live, runs = tmp_path / "n", tmp_path / "runs"
    seed(live)
    ticks = iter(datetime(2026, 12, day, 3, 30) for day in (17, 18, 19))
    backup = backup_for(live, runs, ticks)
    for _ in range(3):
        report = await backup(tmp_path / "bk", keep=2)
    left = sorted(p.name for p in (tmp_path / "bk").glob("*.notifications.tar.gz"))
    assert left == [
        "rra-20261218-033000.notifications.tar.gz",
        "rra-20261219-033000.notifications.tar.gz",
    ]
    assert len(report.removed) == 1


async def test_backup_without_a_notifications_folder_packs_an_empty_archive(tmp_path):
    """알림을 한 번도 쓰지 않은 서버 — 묶음은 비어 있고 복원도 문제없다."""
    live, runs = tmp_path / "never-created", tmp_path / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    report = await backup_for(live, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    assert report.notifications == {"files": 0, "bytes": 0, "skipped": 0}
    restored = restore_for(live, runs)(report.path, tmp_path / "restored")
    assert restored.notifications == {"files": 0, "bytes": 0}
    assert FileInbox(tmp_path / "restored" / "data" / "notifications").items(STAFF) == []


async def test_copy_from_before_this_change_restores_without_notifications(tmp_path):
    runs = tmp_path / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    old = BackupDatabase(
        SqliteMaintenance(),
        clock=lambda: datetime(2026, 12, 1, 3, 30),
        runs=TarRunArchive(runs),
        shelf=BackupShelf(),
    )
    report = await old(tmp_path / "bk")
    assert report.notifications == {}
    restored = restore_for(tmp_path / "n", runs)(report.path, tmp_path / "restored")
    assert restored.complete and restored.notifications == {}
    assert not (tmp_path / "restored" / "data" / "notifications").exists()


async def test_unsafe_notification_archive_is_rejected(tmp_path):
    """묶음 안 이름이 대상 폴더 밖을 가리키면 풀지 않는다(run 묶음과 같은 검사)."""
    import io

    live, runs = tmp_path / "n", tmp_path / "runs"
    seed(live)
    report = await backup_for(live, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    archive = report.path.parent / f"{report.path.stem}.notifications.tar.gz"
    archive.unlink()
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("../../outside/prefs.json")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"{}"))
    with pytest.raises(ArchiveRejected):
        restore_for(live, runs)(report.path, tmp_path / "restored")
    assert not (tmp_path / "outside").exists()
