"""기한 알림을 보낸 기록 파일 (ADR 0096) — 날짜별 JSONL, 폴더 700·파일 600,
오래된 날 지우기, 꼴 검사."""

from __future__ import annotations

import json
import stat
from datetime import date

import pytest

from rra.adapters.deadlines import FileDeadlineNoticeLog
from rra.adapters.fake.deadlines import MemoryDeadlineNoticeLog
from rra.application.ports.deadline_notices import DeadlineNoticeLogPort

DAY = date(2027, 1, 24)
USER = "staff-aaaaaaaaaaaa"
PID = "p-aaaaaaaaaaa1"


@pytest.mark.parametrize(
    "make",
    [lambda tmp: FileDeadlineNoticeLog(tmp / "deadlines"), lambda tmp: MemoryDeadlineNoticeLog()],
)
def test_both_logs_follow_the_port(tmp_path, make):
    log = make(tmp_path)
    assert isinstance(log, DeadlineNoticeLogPort)
    assert log.sent(DAY, USER, PID, "kickoff") is False
    log.record(DAY, USER, PID, "kickoff")
    log.record(DAY, USER, PID, "kickoff")  # 두 번 적어도 한 줄
    assert log.sent(DAY, USER, PID, "kickoff") is True
    assert log.sent(DAY, USER, PID, "midterm") is False
    assert log.sent(date(2027, 1, 25), USER, PID, "kickoff") is False  # 날마다 따로


def test_file_log_permissions_contents_and_pruning(tmp_path):
    root = tmp_path / "deadlines"
    log = FileDeadlineNoticeLog(root, keep_days=30)
    log.record(date(2026, 12, 1), USER, PID, "kickoff")
    log.record(DAY, USER, PID, "progress_2027q1")
    folder = root / "sent"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    path = folder / "2027-01-24.jsonl"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows == [{"user": USER, "project": PID, "key": "progress_2027q1"}]  # 제목·이름 없음
    assert not (folder / "2026-12-01.jsonl").exists()  # 30일보다 오래된 날은 지운다
    (folder / "notes.txt").write_text("다른 파일")  # 날짜 꼴이 아닌 파일은 건드리지 않는다
    log.record(date(2027, 3, 1), USER, PID, "midterm")
    assert (folder / "notes.txt").exists()


@pytest.mark.parametrize(
    ("user", "pid", "key"),
    [
        ("../x", PID, "kickoff"),
        (USER, "p-short", "kickoff"),
        (USER, PID, "Bad Key"),
        ("", PID, "kickoff"),
    ],
)
def test_file_log_refuses_odd_values(tmp_path, user, pid, key):
    with pytest.raises(ValueError):
        FileDeadlineNoticeLog(tmp_path).record(DAY, user, pid, key)


# ── 깨진 기록 파일 — 읽을 수 있는 줄만 살리고, 적을 때 다시 써서 스스로 고쳐진다 ──
GOOD = b'{"user":"staff-aaaaaaaaaaaa","project":"p-aaaaaaaaaaa1","key":"midterm"}\n'
BROKEN_BYTES = b'{"user":"\xff\xfe","project":"p-aaaaaaaaaaa1","key":"kickoff"}\n'
TRUNCATED = b'{"user":"staff-aaaaaaaaaaaa","proj'


@pytest.mark.parametrize("damage", [BROKEN_BYTES, TRUNCATED], ids=["utf8", "truncated"])
def test_damaged_file_keeps_readable_rows_and_heals(tmp_path, damage):
    log = FileDeadlineNoticeLog(tmp_path)
    path = tmp_path / "sent" / "2027-01-24.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes(GOOD + damage)
    assert log.sent(DAY, USER, PID, "midterm") is True  # 살린 줄
    assert log.sent(DAY, USER, PID, "kickoff") is False  # 예외가 아니라 "보낸 적 없음"
    log.record(DAY, USER, PID, "kickoff")
    lines = path.read_bytes().decode("utf-8").splitlines()
    assert [json.loads(x)["key"] for x in lines] == ["midterm", "kickoff"]  # 깨진 줄은 사라졌다
    assert log.sent(DAY, USER, PID, "kickoff") is True
    # 고쳐진 뒤 같은 것을 또 적어도 파일은 그대로
    before = path.read_bytes()
    log.record(DAY, USER, PID, "kickoff")
    assert path.read_bytes() == before
