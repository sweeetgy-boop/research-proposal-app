"""빠진 정기 백업 따라잡기 전체 흐름 (ADR 0129) — 임시 폴더의 실제 SQLite·run 폴더, 실제 명령,
실제 알림함, 그리고 복원까지."""

import asyncio
import errno
import os
import plistlib
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from pydantic import SecretStr

from rra.adapters.backup import BackupFiles
from rra.adapters.notify import FileAdminInbox
from rra.application.ports.photos import StoredPhoto
from rra.compose_ext._backup import build_backup_watch
from rra.composition import (
    build_api,
    build_db_maintenance,
    build_db_restore,
    build_notifier,
    build_photo_store,
    build_repository,
)
from rra.domain.models import Chunk, Document
from rra.domain.rules.backup_schedule import BackupSettings
from rra.settings import Settings
from tests.entrypoints.test_projects_api import make_settings
from tests.fakes import FakeEmbedding, FakeLLM

ROOT = Path(__file__).parents[1]


def test_config_matches_the_scheduled_job():
    """config/backup.yaml 과 저장소의 launchd 설정이 어긋나면 여기서 멈춘다."""
    cfg = BackupSettings(**yaml.safe_load((ROOT / "config/backup.yaml").read_text("utf-8")))
    with (ROOT / "deploy/launchd/com.rra.backup.plist").open("rb") as f:
        job = plistlib.load(f)
    args, at = job["ProgramArguments"], job["StartCalendarInterval"]
    assert set(at) == {"Hour", "Minute"}
    assert cfg.run_at == f"{at['Hour']:02d}:{at['Minute']:02d}"
    assert cfg.keep == int(args[args.index("--keep") + 1])
    assert args[args.index("--out") + 1] == f"{job['WorkingDirectory']}/{cfg.folder}"


@pytest.fixture
async def settings(tmp_path, monkeypatch):
    """임시 폴더의 실제 자료 — 백업 명령을 따로 띄운 프로세스로 돌릴 수 있게."""
    # 백업 명령은 임베딩 패키지가 깔려 있는지만 보고 불러오지 않는다. CI 에는 없으므로 불러오면
    # 실패하는 대역을 자식 프로세스에 보인다.
    stub = tmp_path / "stub/sentence_transformers"
    stub.mkdir(parents=True)
    (stub / "__init__.py").write_text('raise ImportError("backup must not load the model")')
    monkeypatch.setenv("PYTHONPATH", str(stub.parent))
    config = tmp_path / "config"
    shutil.copytree(ROOT / "config", config, ignore=shutil.ignore_patterns("*.hwpx"))
    settings = Settings(
        _env_file=None,
        config_dir=config,
        data_dir=tmp_path / "data",
        db_path=tmp_path / "data/rra.sqlite",
        runs_dir=tmp_path / "runs",
    )
    path = config / "backup.yaml"
    text = path.read_text("utf-8").replace("min_free_mb: 2048", "min_free_mb: 0")
    assert "\nenabled: false\n" in text  # 배포 기본은 꺼짐 (ADR 0154) — 여기서는 켠 때를 본다
    path.write_text(text.replace("\nenabled: false\n", "\nenabled: true\n"))
    repo = build_repository(FakeEmbedding(), settings)
    doc = Document(doc_id="own:1", source="own", doc_type="rnd_project", title="지어낸 과제")
    await repo.upsert([doc], [Chunk(chunk_id="own:1#0", doc_id="own:1", ordinal=0, text="배수로")])
    (tmp_path / "runs/staff-a/r1").mkdir(parents=True)
    (tmp_path / "runs/staff-a/r1/state.json").write_text("{}")
    return settings


async def test_missed_backup_is_made_told_and_restores(settings, tmp_path):
    watch = build_backup_watch(settings, notifier=build_notifier(settings))
    assert await watch.check() == "ok"  # 새 설치 — 사본이 하나도 없다
    folder = tmp_path / "data/backups"
    (first,) = folder.glob("rra-*.sqlite")
    # 그 사본이 사흘 전 것이었다면 — 그 뒤 정기 백업이 빠졌다
    old = datetime.now() - timedelta(days=3)
    for file in list(folder.glob(f"{first.stem}.*")):
        file.rename(folder / file.name.replace(first.stem, f"rra-{old:%Y%m%d-%H%M%S}"))
    shutil.rmtree(tmp_path / "data/backup_watch")

    # 앱이 다시 떴다. 앱의 저장소는 DB 를 연 채로다
    assert await build_backup_watch(settings, notifier=build_notifier(settings)).check() == "ok"
    assert (
        await build_backup_watch(settings, notifier=build_notifier(settings)).check() == "fine"
    )  # 또 다시 띄워도
    copies = sorted(folder.glob("rra-*.sqlite"))
    assert len(copies) == 2 and not list(folder.glob(".*part*"))
    notes = FileAdminInbox(tmp_path / "data/notifications").items("admin")
    titles = [n.title for n in notes]
    assert len(titles) == 2 and all("마쳤습니다" in t for t in titles)
    assert sum("정기 백업이 빠졌습니다" in t for t in titles) == 1

    report = build_db_restore(settings)(copies[-1], tmp_path / "back")
    assert report.tables["documents"] == 1 and report.complete
    assert (tmp_path / "back/runs/staff-a/r1/state.json").read_text() == "{}"


async def test_damaged_database_keeps_the_whole_copies(settings, tmp_path):
    """색인 한 줄이 사라진 DB — 백업은 되지만 사본이 온전하지 않다. 보관 수를 3 으로 줄여 본다."""
    path = tmp_path / "config/backup.yaml"
    path.write_text(path.read_text("utf-8").replace("keep: 7", "keep: 3"))
    watch = build_backup_watch(settings, notifier=build_notifier(settings))
    assert watch.runner.command[-2:] == ["--keep", "3"]
    assert await watch.check() == "ok"
    folder = tmp_path / "data/backups"
    (first,) = folder.glob("rra-*.sqlite")
    good = [f"rra-{datetime.now() - timedelta(days=n):%Y%m%d}-000000" for n in (4, 3, 2)]
    for file in list(folder.glob(f"{first.stem}.*")):
        for stem in good:
            shutil.copy2(file, folder / file.name.replace(first.stem, stem))
        file.unlink()
    shutil.rmtree(tmp_path / "data/backup_watch")
    conn = sqlite3.connect(tmp_path / "data/rra.sqlite")
    conn.execute("DELETE FROM chunks_fts_data WHERE id > 10")
    conn.commit()

    watch = build_backup_watch(settings, notifier=build_notifier(settings))
    now = datetime.now()
    for day in range(4):
        watch.now = lambda day=day: now + timedelta(days=day)
        assert await watch.check() == "damaged"
        stems = {p.stem for p in folder.glob("rra-*.sqlite")}
        assert set(good) <= stems and len(stems) == 4
        await asyncio.sleep(1.1)  # 사본 이름이 초 단위다
    titles = [n.title for n in FileAdminInbox(tmp_path / "data/notifications").items("admin")]
    assert any("자료 점검이 필요합니다" in t for t in titles)

    conn.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")
    conn.commit()
    conn.close()
    shutil.rmtree(tmp_path / "data/backup_watch")
    watch = build_backup_watch(settings, notifier=build_notifier(settings))
    assert await watch.check() == "ok"
    assert all(c.whole for c in await watch.folder.copies())
    assert len(list(folder.glob("rra-*.sqlite"))) == 3


@pytest.mark.skipif(os.geteuid() == 0, reason="root 는 권한을 보지 않는다")
@pytest.mark.parametrize("what", ["lock", "dir500", "dir000", "full"])
async def test_backup_folder_trouble_is_told_once(settings, tmp_path, monkeypatch, what):
    """잠금 파일·폴더 권한이 없거나 디스크가 꽉 차 잠금 파일을 못 만든다 — 알린다."""
    folder = tmp_path / "data/backups"
    folder.mkdir()
    old = datetime.now() - timedelta(days=2)
    copy = folder / f"rra-{old:%Y%m%d}-033000.sqlite"
    shutil.copy2(tmp_path / "data/rra.sqlite", copy)
    if what == "lock":
        (folder / ".backup.lock").touch()
        (folder / ".backup.lock").chmod(0)
    elif what == "full":

        def acquire(self, _folder):
            raise OSError(errno.ENOSPC, "full")

        monkeypatch.setattr(BackupFiles, "acquire", acquire)
        monkeypatch.setattr(
            shutil, "disk_usage", lambda _p: SimpleNamespace(total=1, used=1, free=0)
        )
    else:
        folder.chmod(0o500 if what == "dir500" else 0)
    watch = build_backup_watch(settings, notifier=build_notifier(settings))
    now = datetime.now()
    try:
        got = []
        for turn in range(4):
            watch.now = lambda turn=turn: now + timedelta(minutes=30 * turn)
            got.append(await watch.check())
    finally:
        folder.chmod(0o700)
    assert got == [("disk" if what == "full" else "failed"), "waiting"] * 2
    notes = FileAdminInbox(tmp_path / "data/notifications").items("admin")
    assert len(notes) == 1 and "못했습니다" in notes[0].title


async def test_lifespan_starts_and_stops_the_watch_and_fake_mode_has_none(tmp_path, monkeypatch):
    settings = make_settings(tmp_path, core_only=True)
    assert build_backup_watch(settings, notifier=build_notifier(settings)) is None
    calls = []

    class Watch:
        def start(self):
            calls.append("start")

        async def stop(self):
            calls.append("stop")

    monkeypatch.setattr("rra.compose_ext._backup.build_backup_watch", lambda *a, **kw: Watch())
    app = build_api(settings)
    assert calls == []
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
        assert calls == ["start"]
    assert calls == ["start", "stop"]


def old_copies(tmp_path):
    """새벽 백업이 남긴 것 — 8벌(보관 수보다 많다)·사진 창고·끊긴 조각."""
    folder = tmp_path / "data/backups"
    for name in (
        *(
            f"rra-202612{day}-033000.{ext}"
            for day in range(11, 19)
            for ext in ("sqlite", "runs.tar.gz")
        ),
        "photos/staff-a/runs/20261215090000-0a1b2c3d/x.jpg",
        ".rra-20261219-033000.part.sqlite",
    ):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("old")
    return folder


def snapshot(folder):
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*") if p.is_file()}


async def test_shipped_settings_make_no_backup_and_say_nothing(settings, tmp_path, monkeypatch):
    """저장소의 설정 그대로 앱을 띄운다 (ADR 0154) — 백업하지도 알리지도 않고, 전에 만든 새벽 백업을
    건드리지 않는다. 사진 보관함 정리는 하루 한 번 할 일로 이어진다."""
    shutil.copy2(ROOT / "config/backup.yaml", tmp_path / "config/backup.yaml")
    settings = settings.model_copy(
        update={"api_token": SecretStr("t" * 40), "static_dir": str(tmp_path / "web")}
    )
    monkeypatch.setattr(
        "rra.adapters.backup.CommandBackup.__init__", lambda *a, **kw: pytest.fail("백업 명령")
    )
    folder = old_copies(tmp_path)
    kept = snapshot(folder)
    photos = build_photo_store(settings)
    now = datetime.now(UTC)
    old = photos.stage("staff-a", b"old", StoredPhoto(uploaded_at=now - timedelta(hours=73))).id
    new = photos.stage("staff-a", b"new", StoredPhoto(uploaded_at=now)).id
    app = build_api(settings, repo=build_repository(FakeEmbedding(), settings), llm=FakeLLM([]))
    jobs = app.state.api_context.daily_jobs
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.1)
        ran = await jobs.run("photo_sweep", now=datetime.now().replace(hour=9))
        assert ran.ran["photo_sweep"].status == "ok"
    assert {"label": "사진 보관함 정리"}.items() <= jobs.rows()[-1].items()
    staging = tmp_path / "data/photos/staff-a/staging"
    assert {p.stem for p in staging.iterdir()} == {new} and old != new
    assert snapshot(folder) == kept
    assert not (tmp_path / "data/backup_watch").exists()
    assert FileAdminInbox(tmp_path / "data/notifications").items("admin") == []


async def test_backup_before_a_deploy_leaves_the_old_nightly_copies(settings, tmp_path):
    """배포 직전 백업(`--out data/backups-predeploy --keep 5`)은 옛 새벽 백업을 지우지 않는다."""
    old = old_copies(tmp_path)
    kept = snapshot(old)
    _, backup = build_db_maintenance(settings, repo=build_repository(FakeEmbedding(), settings))
    start = datetime(2027, 1, 1, 9)
    for day in range(6):
        backup.clock = lambda day=day: start + timedelta(days=day)
        report = await backup(tmp_path / "data/backups-predeploy", keep=5)
    assert len(report.kept) == 5 and snapshot(old) == kept
    assert "data/backups" not in (ROOT / "tools/deploy.sh").read_text("utf-8")


def test_switch_off_builds_nothing(tmp_path):
    (tmp_path / "backup.yaml").write_text("enabled: false\n")
    assert build_backup_watch(Settings(_env_file=None, config_dir=tmp_path), notifier=None) is None
    (tmp_path / "backup.yaml").unlink()
    assert build_backup_watch(Settings(_env_file=None, config_dir=tmp_path), notifier=None) is None
