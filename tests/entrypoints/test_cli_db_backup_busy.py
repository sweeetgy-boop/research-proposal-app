"""`rra db backup` — 다른 백업이 도는 동안과 온전하지 않은 사본 (ADR 0129)."""

import signal
import time
from pathlib import Path

import pytest

from rra.adapters.backup import BackupFiles
from rra.composition import build_db_maintenance
from rra.entrypoints import cli
from rra.settings import Settings
from tests.entrypoints.test_cli_db_restore import Repo


@pytest.fixture(autouse=True)
def _limit():
    """기다리지 않기가 깨지면 명령이 10분을 기다린다 — 그 전에 실패시킨다."""

    def late(*_):
        raise AssertionError("명령이 기다리고 있다")

    before = signal.signal(signal.SIGALRM, late)
    signal.setitimer(signal.ITIMER_REAL, 20)
    yield
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, before)


class Hollow(Repo):
    async def backup(self, target):
        path = await super().backup(target)
        path.write_bytes(path.read_bytes()[:4096] + bytes(path.stat().st_size - 4096))
        return path


def use(monkeypatch, tmp_path, repo):
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    monkeypatch.setattr(
        "rra.composition.build_db_maintenance", lambda s: build_db_maintenance(s, repo=repo)
    )


def run(folder: Path, *more):
    return cli.main(["db", "backup", "--out", str(folder), *more])


def test_skip_if_busy_does_not_wait_and_says_so(monkeypatch, capsys, tmp_path):
    use(monkeypatch, tmp_path, Repo())
    other = BackupFiles()
    assert other.acquire(tmp_path / "bk")
    began = time.monotonic()
    assert run(tmp_path / "bk", "--skip-if-busy") == 75
    assert time.monotonic() - began < 1 and "다른 백업이 돌고" in capsys.readouterr().err
    assert not list((tmp_path / "bk").glob("rra-*"))
    other.release()
    assert run(tmp_path / "bk", "--skip-if-busy") == cli.EXIT_OK


def test_damaged_copy_is_kept_and_reported(monkeypatch, capsys, tmp_path):
    use(monkeypatch, tmp_path, Repo())
    assert run(tmp_path / "bk") == cli.EXIT_OK and not capsys.readouterr().err
    (copy,) = (tmp_path / "bk").glob("rra-*.sqlite")
    old = copy.with_name("rra-20261201-033000.sqlite")
    for file in list(copy.parent.glob(f"{copy.stem}.*")):
        file.rename(file.with_name(file.name.replace(copy.stem, old.stem)))
    use(monkeypatch, tmp_path, Hollow())
    assert run(tmp_path / "bk", "--keep", "1") == cli.EXIT_OK
    assert "온전하지 않습니다" in capsys.readouterr().err and old.exists()


def test_existing_name_is_refused_in_korean(monkeypatch, capsys, tmp_path):
    use(monkeypatch, tmp_path, Repo())
    (tmp_path / "snap.sqlite").write_bytes(b"x")
    assert run(tmp_path / "snap.sqlite") == cli.EXIT_ERROR
    assert "오류: 같은 이름의 사본이 이미 있습니다" in capsys.readouterr().err
