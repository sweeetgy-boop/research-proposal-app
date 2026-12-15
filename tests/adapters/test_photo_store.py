"""사진 저장소 (data/photos) — 권한·소유자 격리·하드 링크·72시간 정리·백업 목록 (계약 3절)."""

from __future__ import annotations

import stat
from datetime import UTC, datetime, timedelta

from rra.adapters.photos.file_store import FilePhotoStore
from rra.adapters.photos.upload_log import FilePhotoUploadLog
from rra.application.ports.photos import PhotoStorePort, StoredPhoto

T0 = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
RUN = "20261215090000-0a1b2c3d"
JPG = b"\xff\xd8\xff\xe0 pattern"


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def make(tmp_path):
    clock = Clock()
    return FilePhotoStore(tmp_path / "photos", clock=clock), clock


def meta(**kw):
    return StoredPhoto(width=2000, height=1500, format="jpeg", source_format="heic", **kw)


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_port_and_permissions(tmp_path):
    store, _ = make(tmp_path)
    assert isinstance(store, PhotoStorePort)
    saved = store.stage("staff-abc", JPG, meta())
    assert len(saved.id) == 32 and saved.bytes == len(JPG) and saved.sha256
    folder = tmp_path / "photos" / "staff-abc" / "staging"
    assert mode(tmp_path / "photos") == 0o700 and mode(folder) == 0o700
    assert mode(folder / f"{saved.id}.jpg") == 0o600 and mode(folder / f"{saved.id}.json") == 0o600
    record = (folder / f"{saved.id}.json").read_text()
    assert "name" not in record and "heic" in record  # 원래 파일 이름 없음
    assert store.load_staged("staff-abc", saved.id) == (JPG, "image/jpeg")
    assert store.count_staged("staff-abc") == 1


def test_owner_isolation_and_bad_ids(tmp_path):
    store, _ = make(tmp_path)
    pid = store.stage("staff-abc", JPG, meta()).id
    assert store.load_staged("guest-other", pid) is None  # 남의 것 = 없음
    assert store.staged("guest-other", [pid]) == {}
    assert store.load_staged("../staff-abc", pid) is None
    assert store.load_staged("staff-abc", "../" + pid) is None
    assert store.load_staged("staff-abc", pid.upper()) is None
    assert store.load("staff-abc", "../x", pid) is None
    assert store.delete_staged("guest-other", pid) is False
    assert store.load_staged("staff-abc", pid) is not None


def test_adopt_links_into_run_and_keeps_staging(tmp_path):
    store, _ = make(tmp_path)
    pid = store.stage("staff-abc", JPG, meta()).id
    got = store.adopt("staff-abc", RUN, [pid, "f" * 32])
    assert list(got) == [pid] and got[pid].width == 2000  # 없는 id 는 빠진다
    run_file = tmp_path / "photos" / "staff-abc" / "runs" / RUN / f"{pid}.jpg"
    staged_file = tmp_path / "photos" / "staff-abc" / "staging" / f"{pid}.jpg"
    assert run_file.stat().st_ino == staged_file.stat().st_ino  # 하드 링크
    assert store.load("staff-abc", RUN, pid) == (JPG, "image/jpeg")
    assert store.load_staged("staff-abc", pid) is not None  # 보관함 사본은 남는다
    # 다시 adopt — 이미 제안서 폴더에 있으면 그대로
    assert list(store.adopt("staff-abc", RUN, [pid])) == [pid]
    assert store.count("staff-abc", RUN) == 1
    # 보관함에서 지워도 제안서 폴더의 것은 남는다
    store.delete_staged("staff-abc", pid)
    assert store.load("staff-abc", RUN, pid) == (JPG, "image/jpeg")
    store.delete_run("staff-abc", RUN)
    assert store.load("staff-abc", RUN, pid) is None


def test_staging_expires_after_72_hours(tmp_path):
    store, clock = make(tmp_path)
    pid = store.stage("staff-abc", JPG, meta()).id
    clock.now = T0 + timedelta(hours=71)
    assert store.staged("staff-abc", [pid])
    clock.now = T0 + timedelta(hours=72)
    assert store.staged("staff-abc", [pid]) == {}  # 기간이 지나면 지우기 전에도 없음
    assert store.adopt("staff-abc", RUN, [pid]) == {}


def test_sweep_removes_expired_staging_and_dead_runs(tmp_path):
    store, clock = make(tmp_path)
    old = store.stage("staff-abc", JPG, meta()).id
    clock.now = T0 + timedelta(hours=10)
    fresh = store.stage("staff-abc", JPG, meta()).id
    store.adopt("staff-abc", RUN, [fresh])
    other = "20261215090000-ffffffff"
    store.adopt("staff-abc", other, [fresh])
    now = T0 + timedelta(hours=73)
    dry = store.sweep(now, alive=lambda u, r: r == RUN, dry_run=True)
    assert (dry.staged_removed, dry.runs_removed) == (1, 1)
    assert store.load("staff-abc", other, fresh) is not None  # dry-run 은 지우지 않는다
    report = store.sweep(now, alive=lambda u, r: r == RUN)
    assert (report.staged_removed, report.runs_removed, report.kept) == (1, 1, 1)
    assert not (tmp_path / "photos" / "staff-abc" / "staging" / f"{old}.jpg").exists()
    assert store.load("staff-abc", RUN, fresh) is not None
    assert store.load("staff-abc", other, fresh) is None


def test_backup_files_lists_only_run_photos(tmp_path):
    store, _ = make(tmp_path)
    pid = store.stage("staff-abc", JPG, meta()).id
    store.stage("staff-abc", JPG, meta())  # 보관함만 — 백업 안 함
    store.adopt("staff-abc", RUN, [pid])
    rels = sorted(rel for rel, _p in store.backup_files())
    assert rels == [f"staff-abc/runs/{RUN}/{pid}.jpg", f"staff-abc/runs/{RUN}/{pid}.json"]


def test_free_bytes(tmp_path):
    store, _ = make(tmp_path)
    assert (store.free_bytes() or 0) > 0


def test_upload_log_counts_and_prunes(tmp_path):
    log = FilePhotoUploadLog(tmp_path / "cache" / "photo_uploads.json")
    log.record("staff-abc", T0 - timedelta(days=2))
    log.record("staff-abc", T0)
    log.record("staff-abc", T0 + timedelta(minutes=1))
    assert len(log.recent("staff-abc", T0 + timedelta(minutes=2))) == 2
    assert log.recent("guest-x", T0) == []
    assert mode(tmp_path / "cache" / "photo_uploads.json") == 0o600
