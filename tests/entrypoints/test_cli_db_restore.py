"""`rra db backup` → `rra db restore` (ADR 0087) — 명령 출력·종료 코드·덮어쓰기 거절."""

import json
import sqlite3
from pathlib import Path

from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.adapters.runs.archive import TarRunArchive
from rra.entrypoints import cli
from rra.settings import Settings
from tests.ids import new_notification_id
from tests.periodicals import issue as weekly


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


def test_backup_and_restore_carry_the_notifications_folder(monkeypatch, capsys, tmp_path):
    """`rra db backup` 이 알림 폴더를 함께 묶고 `rra db restore` 가 제자리에 되살린다 (ADR 0093)."""
    from rra import composition
    from rra.adapters.notify import FileInbox
    from rra.domain.models.notification import Notification, NotifyPrefs

    staff, address = "staff-0123456789ab", "fixture-not-a-person-01@korail.com"
    runs = tmp_path / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    (runs / "local" / "r1" / "state.json").write_text("{}")
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=runs)
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    real = composition.build_db_maintenance
    monkeypatch.setattr("rra.composition.build_db_maintenance", lambda s: real(s, repo=Repo()))
    inbox = FileInbox(tmp_path / "data" / "notifications")
    inbox.add(
        staff,
        Notification(
            id=new_notification_id(), audience="user", user=staff, kind="deadline", title="알림"
        ),
        keep=9,
    )
    inbox.save_prefs(staff, NotifyPrefs(email=address))

    assert cli.main(["db", "backup", "--out", str(tmp_path / "bk"), "--keep", "7"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "알림 폴더: 파일 2개" in out and ".notifications.tar.gz" in out
    assert address not in out and staff not in out  # 건수만
    copy = next((tmp_path / "bk").glob("rra-*.sqlite"))

    to = tmp_path / "restored"
    assert cli.main(["db", "restore", "--from", str(copy), "--to", str(to)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "알림 폴더: 파일 2개" in out and "extras/" not in out
    back = FileInbox(to / "data" / "notifications")
    assert [n.title for n in back.items(staff)] == ["알림"]
    assert back.load_prefs(staff).email == address


def test_backup_and_restore_carry_feature_data_folders(monkeypatch, capsys, tmp_path):
    """오류·건의 접수(data/feedback/reports)·기한 알림 기록(data/deadlines)이 묶음마다 한 줄로
    나오고 제자리에 되살아난다 (ADR 0102). 선택 기록(data/feedback/*.jsonl)은 묶지 않는다."""
    from rra import composition

    runs = tmp_path / "runs"
    (runs / "local" / "r1").mkdir(parents=True)
    (runs / "local" / "r1" / "state.json").write_text("{}")
    data = tmp_path / "data"
    (data / "feedback" / "reports").mkdir(parents=True)
    (data / "feedback" / "reports" / "reports.jsonl").write_text('{"text": "지어낸 접수"}\n')
    (data / "feedback" / "similar_choices.jsonl").write_text("{}\n")
    (data / "deadlines" / "sent").mkdir(parents=True)
    (data / "deadlines" / "sent" / "2026-12-19.jsonl").write_text("{}\n")
    issue = FilePeriodicalStore(data / "periodicals").create(weekly())[0]
    settings = Settings(_env_file=None, data_dir=data, runs_dir=runs)
    monkeypatch.setattr("rra.composition.load_settings", lambda: settings)
    real = composition.build_db_maintenance
    monkeypatch.setattr("rra.composition.build_db_maintenance", lambda s: real(s, repo=Repo()))

    assert cli.main(["db", "backup", "--out", str(tmp_path / "bk"), "--keep", "7"]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "정기 보고서: 파일 " in out and ".periodicals.tar.gz" in out
    assert "오류·건의 접수: 파일 1개, " in out and "기한 알림 기록: 파일 1개, " in out
    assert ".feedback.tar.gz" in out and ".deadlines.tar.gz" in out
    assert "지어낸 접수" not in out and "reports.jsonl" not in out  # 건수만
    copy = next((tmp_path / "bk").glob("rra-*.sqlite"))

    to = tmp_path / "restored"
    assert cli.main(["db", "restore", "--from", str(copy), "--to", str(to)]) == cli.EXIT_OK
    out = capsys.readouterr().out
    assert "오류·건의 접수: 파일 1개, " in out and "기한 알림 기록: 파일 1개, " in out
    assert "extras/" not in out
    assert (to / "data/feedback/reports/reports.jsonl").read_text() == '{"text": "지어낸 접수"}\n'
    assert (to / "data/deadlines/sent/2026-12-19.jsonl").read_text() == "{}\n"
    assert not (to / "data/feedback/similar_choices.jsonl").exists()
    assert FilePeriodicalStore(to / "data/periodicals").get(issue.id) == issue


def test_feature_archive_locations_follow_the_data_folder(tmp_path):
    from rra.composition import build_feature_archives

    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    found = build_feature_archives(settings)
    # 기능이 늘면 묶음도 는다 — 정해진 것이 빠지지 않았는지만 본다
    assert {"deadlines", "feedback", "shares"} <= set(found)
    assert found["shares"].rel == "shares"
    assert found["shares"].archive.root == (tmp_path / "data" / "shares")
    assert found["feedback"].rel == "feedback/reports"
    assert found["feedback"].archive.root == (tmp_path / "data" / "feedback" / "reports")
    assert found["deadlines"].rel == "deadlines"
    assert found["deadlines"].archive.root == (tmp_path / "data" / "deadlines")


def test_every_feature_archive_has_a_korean_label(tmp_path):
    """백업·복원 출력에 묶음 이름(영문)이 그대로 찍히지 않게 — 묶음이 늘면 이름표도 함께."""
    from rra.composition import build_feature_archives

    settings = Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs")
    names = set(build_feature_archives(settings))
    missing = names - set(cli._FEATURE_ARCHIVE_LABELS)
    assert not missing, f"cli._FEATURE_ARCHIVE_LABELS 에 이름표가 없는 묶음: {sorted(missing)}"
    assert cli._FEATURE_ARCHIVE_LABELS["shares"] == "공유·의견"


def test_feature_archive_lines_show_the_label(capsys):
    cli._print_feature_archives({"shares": {"files": 3, "bytes": 1200}})
    out = capsys.readouterr().out
    assert out == "  공유·의견: 파일 3개, 1,200바이트\n" and "shares" not in out


def test_restore_warns_about_photos_of_another_size_and_goes_on(monkeypatch, capsys, tmp_path):
    """목록과 크기가 다른 사진 (ADR 0139) — 작으면(끊긴 것) 빼고 종료 코드 1, 크면 되살리고 0."""
    monkeypatch.setattr(
        "rra.composition.load_settings",
        lambda: Settings(_env_file=None, data_dir=tmp_path / "data", runs_dir=tmp_path / "runs"),
    )
    folder, stem = tmp_path / "bk", "rra-20261201-033000"
    (folder / "photos/local/runs/r1").mkdir(parents=True)
    sqlite3.connect(folder / f"{stem}.sqlite").execute("CREATE TABLE t (x)").connection.close()
    (tmp_path / "runs/local/r1").mkdir(parents=True)
    (tmp_path / "runs/local/r1/state.json").write_text("{}")
    TarRunArchive(tmp_path / "runs").pack(folder / f"{stem}.runs.tar.gz")
    rows = [{"path": "local/runs/r1/a.jpg", "bytes": 3}]
    (folder / f"{stem}.photos.json").write_text(json.dumps({"files": rows}))

    def restore(body: bytes, to: str):
        (folder / "photos/local/runs/r1/a.jpg").write_bytes(body)
        source = str(folder / f"{stem}.sqlite")
        code = cli.main(["db", "restore", "--from", source, "--to", str(tmp_path / to)])
        said = capsys.readouterr()
        return code, said.out, said.err

    code, out, err = restore(b"abc", "same")
    assert code == cli.EXIT_OK and "사진: 1장" in out and err == ""
    code, out, err = restore(b"a", "short")
    assert code == cli.EXIT_ERROR and "사진: 0장" in out and "창고에 없음" not in out
    assert "크기가 다른 사진 1장" in err and "되살리지 않았습니다" in err
    assert "백업 창고에는 남아 있습니다" in err and "제안서 r1 · 사진 a" in err
    assert (tmp_path / "short/runs/local/r1/state.json").exists()  # 복원은 계속한다
    code, out, err = restore(b"abcdef", "larger")
    assert code == cli.EXIT_OK and "사진: 1장" in out
    assert "크기가 다른 사진 1장" in err and "되살렸습니다" in err
    truth = {"bytes": 3, "sha256": "a" * 64}
    (folder / "photos/local/runs/r1/a.json").write_text(json.dumps(truth))
    code, out, err = restore(b"abc", "damaged")
    assert code == cli.EXIT_ERROR and "사진: 1장" in out
    assert "내용이 다른 사진 1장" in err and "확인해 주십시오" in err
    assert "제안서 r1 · 사진 a" in err and "local" not in err
