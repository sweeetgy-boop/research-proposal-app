"""백업·배포가 도는지 보기 (ADR 0147) — 잠그지 않고 보기만."""

import os
import subprocess
import sys

from rra.adapters.backup.files import LOCK_NAME
from rra.adapters.periodicals.server_work import ServerLocks
from rra.adapters.runs.locks import FileLockClaim, try_lock


def locks(tmp_path):
    return ServerLocks(backups=tmp_path / "backups", deploy_lock=tmp_path / "deploy" / ".lock")


def test_nothing_is_running_and_nothing_is_made(tmp_path):
    assert locks(tmp_path).running() == set() and list(tmp_path.iterdir()) == []


def test_a_backup_holds_its_lock(tmp_path):
    (tmp_path / "backups").mkdir()
    claim = FileLockClaim(try_lock(tmp_path / "backups" / LOCK_NAME))
    assert locks(tmp_path).running() == {"backup"}
    claim.release()
    assert locks(tmp_path).running() == set()


def test_what_people_make_is_asked_and_a_broken_answer_counts_as_nothing(tmp_path):
    def broken():
        raise ValueError("지어낸 까닭")

    others = {"generate": broken, "periodical": lambda: True}
    found = ServerLocks(backups=tmp_path, deploy_lock=tmp_path / "x", others=others)
    assert found.running() == {"periodical"}


def test_a_deploy_is_alive_while_its_process_is(tmp_path):
    folder = tmp_path / "deploy" / ".lock"
    folder.mkdir(parents=True)
    assert locks(tmp_path).running() == {"deploy"}  # 번호를 적기 바로 전
    (folder / "pid").write_text(f"{os.getpid()}\n")
    assert locks(tmp_path).running() == {"deploy"}
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    for text in (str(gone.pid), "", "abc", "0", "-1"):
        (folder / "pid").write_text(text)
        assert locks(tmp_path).running() == set(), text
