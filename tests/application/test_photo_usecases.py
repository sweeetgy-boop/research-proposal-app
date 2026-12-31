"""현황 사진 유스케이스 (ADR 0086, 계약 3·4절) — 올리기 제한(크기·횟수·디스크·보관함 장수·형식),
보관함 정리의 안전장치, 백업 창고·사본 목록·정리, run 삭제 연결."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from rra.adapters.backup import BackupShelf
from rra.adapters.fake.photos import InMemoryPhotoUploadLog
from rra.adapters.photos.file_store import FilePhotoStore
from rra.adapters.photos.spool import PhotoSpool
from rra.application.ports.photos import StoredPhoto, SweepReport
from rra.application.usecases.maintain_db import BackupDatabase
from rra.application.usecases.photos import (
    PhotoProblemError,
    PhotoStaging,
    SweepPhotos,
    SweepPhotosDaily,
)
from rra.application.usecases.purge_runs import PurgeRuns
from rra.domain.models import ProposalRequest
from rra.domain.rules.photo_intake import PhotoSettings
from tests.fakes import FakePhotoIntake, FakePhotoStore, InMemoryRunStore

USER = "staff-abc"
REQ = ProposalRequest(current_state="a", root_cause="b", limitation="c", goal="d")
T0 = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
JPG = b"\xff\xd8\xff\xe0" + b"x" * 100


async def body(data: bytes, chunk: int = 32):
    for i in range(0, len(data), chunk):
        yield data[i : i + chunk]


def staging(tmp_path, *, store=None, settings=None, intake=None, clock=lambda: T0):
    return PhotoStaging(
        store or FakePhotoStore(),
        intake or FakePhotoIntake(),
        InMemoryPhotoUploadLog(),
        settings or PhotoSettings(),
        spool=PhotoSpool(tmp_path / "photos" / "tmp"),
        clock=clock,
    )


async def code_of(coro) -> str:
    with pytest.raises(PhotoProblemError) as err:
        await coro
    return err.value.problem.code


async def test_upload_sniffs_content_not_names(tmp_path):
    box = staging(tmp_path)
    view = await box.upload(USER, len(JPG), body(JPG))
    assert view.meta.format == "jpeg" and view.expires_at == T0 + timedelta(hours=72)
    text = "글자 파일".encode() * 20  # 이름만 .jpg
    assert await code_of(box.upload(USER, len(text), body(text))) == "photo_type"
    assert await code_of(box.upload(USER, 0, body(b""))) == "photo_type"
    # 임시 파일은 이름 없이 — 폴더에 남는 것이 없다
    assert list((tmp_path / "photos" / "tmp").iterdir()) == []
    assert (tmp_path / "photos" / "tmp").stat().st_mode & 0o777 == 0o700


async def test_size_is_checked_before_and_while_reading(tmp_path):
    box = staging(tmp_path, settings=PhotoSettings(max_upload_mb=0.001))
    big = JPG * 20
    assert await code_of(box.upload(USER, len(big), body(big))) == "photo_too_large"
    # 선언한 길이보다 많이 보내도 읽는 동안 끊는다
    assert await code_of(box.upload(USER, 10, body(big))) == "photo_too_large"


async def test_rate_limit_counts_failed_uploads_too(tmp_path):
    box = staging(tmp_path, settings=PhotoSettings(uploads_per_window=3))
    bad = b"nope" * 10
    for _ in range(3):
        assert await code_of(box.upload(USER, len(bad), body(bad))) == "photo_type"
    assert await code_of(box.upload(USER, len(JPG), body(JPG))) == "photo_rate"
    assert (await box.upload("guest-team", len(JPG), body(JPG))).meta.id  # 다른 소유자는 따로


async def test_disk_and_staging_limits(tmp_path):
    low = FakePhotoStore(free=1024)
    assert await code_of(staging(tmp_path, store=low).upload(USER, 10, body(JPG))) == "photo_disk"
    full = FakePhotoStore()
    for _ in range(8):
        full.put(USER)
    box = staging(tmp_path, store=full, settings=PhotoSettings(staging_max_files=8))
    assert await code_of(box.upload(USER, 10, body(JPG))) == "photo_staging_full"
    off = staging(tmp_path, settings=PhotoSettings(enabled=False))
    assert await code_of(off.upload(USER, 10, body(JPG))) == "photos_off"


async def test_decoder_refusal_is_passed_on(tmp_path):
    box = staging(tmp_path, intake=FakePhotoIntake(reject="photo_heic_unavailable"))
    assert await code_of(box.upload(USER, len(JPG), body(JPG))) == "photo_heic_unavailable"


def test_sweep_never_deletes_run_folders_it_cannot_judge(tmp_path):
    store = FilePhotoStore(tmp_path / "photos", clock=lambda: T0)
    pid = store.stage(USER, JPG, StoredPhoto(width=10, height=10)).id
    runs = InMemoryRunStore()
    store.adopt(USER, "20261215090000-0a1b2c3d", [pid])
    # run 저장소에 이 소유자가 없다(다른 runs 폴더를 가리키는 설정) → 지우지 않는다
    report = SweepPhotos(store, runs, clock=lambda: T0)()
    assert report.runs_removed == 0 and store.count(USER, "20261215090000-0a1b2c3d") == 1
    # 그 소유자의 run 이 있고 이 run 만 없다 → 지운다
    state = runs.create(USER, REQ, [], "2026-12-15T09:00:00+00:00")
    store.adopt(USER, state.run_id, [pid])
    report = SweepPhotos(store, runs, clock=lambda: T0)(dry_run=True)
    assert report.runs_removed == 1 and store.count(USER, "20261215090000-0a1b2c3d") == 1
    SweepPhotos(store, runs, clock=lambda: T0)()
    assert store.count(USER, "20261215090000-0a1b2c3d") == 0 and store.count(USER, state.run_id)


async def test_daily_sweep_logs_counts_only(caplog):
    ran = []

    def sweep():
        ran.append(1)
        return SweepReport(staged_removed=2, runs_removed=1)

    with caplog.at_level("INFO", logger="rra.photos"):
        assert await SweepPhotosDaily(sweep)(T0.date()) is None
    assert ran == [1] and caplog.messages == ["photos.swept staged=2 runs=1 errors=0"]


class FakeDb:
    async def backup(self, out):
        Path(out).write_bytes(b"db")
        return Path(out)

    async def reindex(self):
        return {}


async def test_backup_keeps_one_photo_store_and_lists_per_copy(tmp_path):
    store = FilePhotoStore(tmp_path / "photos", clock=lambda: T0)
    a = store.stage(USER, JPG, StoredPhoto(width=10, height=10)).id
    b = store.stage(USER, JPG + b"2", StoredPhoto(width=10, height=10)).id
    store.stage(USER, JPG + b"staged-only", StoredPhoto(width=10, height=10))
    run = "20261215090000-0a1b2c3d"
    store.adopt(USER, run, [a, b])
    ticks = iter(datetime(2026, 12, d, 3, 30) for d in range(1, 20))
    swept = []
    backup = BackupDatabase(
        FakeDb(),
        clock=lambda: next(ticks),
        photos=store,
        before=lambda: swept.append(1),
        shelf=BackupShelf(),
    )
    out = tmp_path / "backups"
    out.mkdir()
    first = await backup(out, keep=2)
    assert first.photos == {"copied": 4, "files": 4} and swept == [1]  # 사진 2장 + 기록 2개
    listing = json.loads((out / f"{first.path.stem}.photos.json").read_text())
    assert sorted(r["path"] for r in listing["files"])[0].startswith(f"{USER}/runs/{run}/")
    assert not any("staging" in r["path"] for r in listing["files"])  # 보관함은 백업 안 함
    assert (out / "photos").stat().st_mode & 0o777 == 0o700
    second = await backup(out, keep=2)
    assert second.photos["copied"] == 0  # 바뀌지 않는 파일은 다시 복사하지 않는다
    store.delete_run(USER, run)  # 제안서 삭제
    await backup(out, keep=2)  # 세 번째 — 첫 사본 정리, 둘째 목록이 아직 가리킨다
    assert len(list((out / "photos").rglob("*.jpg"))) == 2
    last = await backup(out, keep=2)  # 네 번째 — 사진을 가리키는 목록이 모두 사라짐
    assert last.photos["pruned"] == 4 and not list((out / "photos").rglob("*.jpg"))


def test_purge_removes_photo_folder_with_the_run(tmp_path):
    runs = InMemoryRunStore()
    state = runs.create(USER, REQ, [], "2026-01-01T00:00:00+00:00")
    state.status = "finalized"
    runs.save_state(state)
    store = FakePhotoStore()
    store.adopt(USER, state.run_id, [store.put(USER)])
    PurgeRuns(runs, 30, clock=lambda: T0, photos=store)(dry_run=False)
    assert store.count(USER, state.run_id) == 0
