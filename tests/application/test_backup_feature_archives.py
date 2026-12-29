"""기능 데이터 묶음 백업·복원 (ADR 0102, 묶음은 ADR 0087 방식) — 오류·건의 접수와
기한 알림 보낸 기록이 복원 뒤 비지 않는다. 접수 내용·소유자 키는 지어낸 것이다.
"""

from __future__ import annotations

import io
import stat
import tarfile
from datetime import date, datetime

import pytest

from rra.adapters import system
from rra.adapters.backup import BackupShelf
from rra.adapters.deadlines import FileDeadlineNoticeLog
from rra.adapters.feedback import FileFeedbackStore
from rra.adapters.persistence.restore import FileBackupRestore
from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports import ArchiveRejected
from rra.application.usecases.maintain_db import BackupDatabase, FeatureArchive, RestoreBackup
from rra.domain.models.feedback import FeedbackReport
from tests.application.test_backup_runs import SqliteMaintenance
from tests.ids import new_feedback_id

OWNER = "staff-0123456789ab"
DAY = date(2026, 12, 19)


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def seed(data):
    """접수 2건(data/feedback/reports)·같은 폴더 위 선택 기록(*.jsonl)·기한 알림 보낸 기록."""
    store = FileFeedbackStore(data / "feedback" / "reports")
    for i, kind in enumerate(("bug", "idea")):
        store.add(
            FeedbackReport(
                id=new_feedback_id(),
                kind=kind,
                text=f"지어낸 접수 {i}",
                screen="홈",
                path="/",
                account_kind="staff",
                created_at=f"2026-12-19T0{i}:00:00+00:00",
                owner=OWNER,
            ),
            keep=10,
        )
    (data / "feedback" / "similar_choices.jsonl").write_text('{"x": 1}\n')  # 묶지 않는다
    log = FileDeadlineNoticeLog(data / "deadlines")
    log.record(DAY, OWNER, "p-000000000001", "kickoff")
    return store


def features(data) -> dict[str, FeatureArchive]:
    return {
        "feedback": FeatureArchive(
            TarRunArchive(data / "feedback" / "reports"), "feedback/reports"
        ),
        "deadlines": FeatureArchive(TarRunArchive(data / "deadlines"), "deadlines"),
    }


def backup_for(data, runs, ticks, **kw):
    return BackupDatabase(
        SqliteMaintenance(),
        clock=lambda: next(ticks),
        runs=TarRunArchive(runs),
        feature_archives=features(data),
        shelf=BackupShelf(),
        **kw,
    )


def restore_for(data, runs):
    return RestoreBackup(FileBackupRestore(), TarRunArchive(runs), feature_archives=features(data))


def run_folder(runs):
    (runs / "local" / "r1").mkdir(parents=True)
    (runs / "local" / "r1" / "state.json").write_text("{}")


async def test_backup_then_restore_brings_back_reports_and_sent_log(tmp_path):
    data, runs = tmp_path / "live" / "data", tmp_path / "live" / "runs"
    run_folder(runs)
    store = seed(data)
    report = await backup_for(data, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    stem = report.path.stem
    fb = report.path.parent / f"{stem}.feedback.tar.gz"
    dl = report.path.parent / f"{stem}.deadlines.tar.gz"
    assert fb in report.extras and dl in report.extras
    assert mode(fb) == 0o600 and mode(dl) == 0o600
    assert report.features["feedback"]["files"] == 1 and report.features["feedback"]["bytes"] > 0
    assert report.features["deadlines"]["files"] == 1
    with tarfile.open(fb) as tar:
        assert sorted(m.name for m in tar if m.isfile()) == ["reports.jsonl"]  # .lock 제외
    with tarfile.open(dl) as tar:
        assert sorted(m.name for m in tar if m.isfile()) == ["sent/2026-12-19.jsonl"]

    to = tmp_path / "restored"
    restored = restore_for(data, runs)(report.path, to)
    assert restored.complete and restored.extras == []
    assert restored.features == {
        "feedback": {"files": 1, "bytes": report.features["feedback"]["bytes"]},
        "deadlines": {"files": 1, "bytes": report.features["deadlines"]["bytes"]},
    }
    back = to / "data" / "feedback" / "reports" / "reports.jsonl"
    assert back.read_bytes() == store.path.read_bytes()
    sent = to / "data" / "deadlines" / "sent" / "2026-12-19.jsonl"
    assert sent.read_bytes() == (data / "deadlines" / "sent" / "2026-12-19.jsonl").read_bytes()
    # 선택 기록(*.jsonl)은 묶지 않았다
    assert not (to / "data" / "feedback" / "similar_choices.jsonl").exists()
    # 되살린 폴더를 기능이 그대로 읽는다 — 같은 날 같은 기한은 다시 보내지 않는다
    assert [r.text for r in FileFeedbackStore(back.parent).items()] == [
        "지어낸 접수 0",
        "지어낸 접수 1",
    ]
    assert FileDeadlineNoticeLog(to / "data" / "deadlines").sent(
        DAY, OWNER, "p-000000000001", "kickoff"
    )
    # 권한 — 폴더 700(한 단계 위 feedback/ 포함)·파일 600
    for folder in (
        to / "data" / "feedback",
        back.parent,
        to / "data" / "deadlines",
        sent.parent,
    ):
        assert mode(folder) == 0o700, folder
    assert mode(back) == 0o600 and mode(sent) == 0o600


async def test_missing_feature_folders_pack_empty_archives(tmp_path):
    """기능을 한 번도 쓰지 않은 서버 — 빈 묶음으로 성공하고 복원도 문제없다."""
    data, runs = tmp_path / "never" / "data", tmp_path / "runs"
    run_folder(runs)
    report = await backup_for(data, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    assert report.features == {
        "feedback": {"files": 0, "bytes": 0, "skipped": 0},
        "deadlines": {"files": 0, "bytes": 0, "skipped": 0},
    }
    restored = restore_for(data, runs)(report.path, tmp_path / "restored")
    assert restored.complete
    assert restored.features == {
        "feedback": {"files": 0, "bytes": 0},
        "deadlines": {"files": 0, "bytes": 0},
    }
    assert FileFeedbackStore(tmp_path / "restored" / "data" / "feedback" / "reports").items() == []


async def test_copy_from_before_this_change_restores_without_feature_folders(tmp_path):
    data, runs = tmp_path / "data", tmp_path / "runs"
    run_folder(runs)
    seed(data)
    old = BackupDatabase(
        SqliteMaintenance(),
        clock=lambda: datetime(2026, 12, 1, 3, 30),
        runs=TarRunArchive(runs),
        shelf=BackupShelf(),
    )
    report = await old(tmp_path / "bk")
    assert report.features == {}
    restored = restore_for(data, runs)(report.path, tmp_path / "restored")
    assert restored.complete and restored.features == {} and restored.extras == []
    assert not (tmp_path / "restored" / "data" / "feedback").exists()
    assert not (tmp_path / "restored" / "data" / "deadlines").exists()


async def test_restore_without_feature_assembly_keeps_archives_in_extras(tmp_path):
    """옛 조립(기능 묶음을 모르는 복원)은 묶음을 extras/ 에 그대로 둔다 — 잃지 않는다."""
    data, runs = tmp_path / "data", tmp_path / "runs"
    run_folder(runs)
    seed(data)
    report = await backup_for(data, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    restored = RestoreBackup(FileBackupRestore(), TarRunArchive(runs))(
        report.path, tmp_path / "restored"
    )
    assert sorted(p.name for p in restored.extras) == ["deadlines.tar.gz", "feedback.tar.gz"]
    assert restored.features == {}


async def test_old_copies_and_their_feature_archives_are_pruned_together(tmp_path):
    data, runs = tmp_path / "data", tmp_path / "runs"
    seed(data)
    ticks = iter(datetime(2026, 12, day, 3, 30) for day in (17, 18, 19))
    backup = backup_for(data, runs, ticks)
    for _ in range(3):
        report = await backup(tmp_path / "bk", keep=2)
    assert len(report.removed) == 1
    for name in ("feedback", "deadlines"):
        left = sorted(p.name for p in (tmp_path / "bk").glob(f"*.{name}.tar.gz"))
        assert left == [
            f"rra-20261218-033000.{name}.tar.gz",
            f"rra-20261219-033000.{name}.tar.gz",
        ]


async def test_unsafe_feature_archive_is_rejected(tmp_path):
    """묶음 안 이름이 대상 폴더 밖을 가리키면 풀지 않는다(run 묶음과 같은 검사)."""
    data, runs = tmp_path / "data", tmp_path / "runs"
    seed(data)
    report = await backup_for(data, runs, iter([datetime(2026, 12, 19, 3, 30)]))(tmp_path / "bk")
    archive = report.path.parent / f"{report.path.stem}.feedback.tar.gz"
    archive.unlink()
    with tarfile.open(archive, "w:gz") as tar:
        info = tarfile.TarInfo("../../../outside/reports.jsonl")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"{}"))
    with pytest.raises(ArchiveRejected):
        restore_for(data, runs)(report.path, tmp_path / "restored")
    assert not (tmp_path / "outside").exists()


@pytest.mark.parametrize("name", ["runs", "notifications", "photos", "Feedback", "a.b", ""])
def test_reserved_or_odd_feature_names_are_refused(tmp_path, name):
    with pytest.raises(ValueError):
        BackupDatabase(
            SqliteMaintenance(),
            feature_archives={name: FeatureArchive(TarRunArchive(tmp_path), "x")},
            shelf=BackupShelf(),
            clock=system.local_now,
        )


@pytest.mark.parametrize("rel", ["../outside", "/abs", "a/../b", ""])
def test_feature_restore_path_must_stay_inside_data(tmp_path, rel):
    with pytest.raises(ValueError):
        FeatureArchive(TarRunArchive(tmp_path), rel)
