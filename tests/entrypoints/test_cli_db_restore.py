"""`rra db backup` → `rra db restore` (ADR 0087) — 명령 출력·종료 코드·덮어쓰기 거절."""

import sqlite3
from pathlib import Path

from rra.entrypoints import cli
from rra.settings import Settings


class Repo:
    async def backup(self, target):
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(target)
        conn.execute("CREATE TABLE documents (id TEXT)")
        conn.execute("INSERT INTO documents VALUES ('d1')")
        conn.commit()
        conn.close()
        return target


def test_backup_then_restore_commands(monkeypatch, capsys, tmp_path):
    from rra import composition

    runs = tmp_path / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    (runs / "local" / "r1" / "state.json").write_text("{}")
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=runs)
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    real = composition.build_db_maintenance
    monkeypatch.setattr("rra.composition.build_db_maintenance", lambda s: real(s, repo=Repo()))

    assert cli.main(["db", "backup", "--out", str(tmp_path / "bk"), "--keep", "7"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "run 폴더: 1개, 파일 1개" in out and ".runs.tar.gz" in out
    copy = next((tmp_path / "bk").glob("rra-*.sqlite"))

    to = tmp_path / "restored"
    assert cli.main(["db", "restore", "--from", str(copy), "--to", str(to)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "표 1개, 행 1개" in out and "run 폴더: 1개, 파일 1개" in out
    assert (to / "runs/local/r1/state.json").read_text() == "{}"
    assert (to / "data/rra.sqlite").is_file()

    # 다시 같은 곳으로 — 덮어쓰지 않는다
    assert cli.main(["db", "restore", "--from", str(copy), "--to", str(to)]) == cli.EXIT_USAGE
    assert "비어 있지 않습니다" in capsys.readouterr().err
    assert (
        cli.main(
            ["db", "restore", "--from", str(tmp_path / "x.sqlite"), "--to", str(tmp_path / "n")]
        )
        == cli.EXIT_USAGE
    )
