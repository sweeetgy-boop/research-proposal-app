"""백업·복원 결과 고정 (ADR 0139) — 파일 일을 어댑터로 옮기기 전 코드(7478b355)가 만든 것과 같은
이름·권한·내용·보고. 운영 백업이 기대는 꼴이라 바뀌면 여기서 멈춘다."""

import hashlib
import json
import sqlite3
import stat
import tarfile
from datetime import datetime
from pathlib import Path

import pytest

from rra.adapters.backup import BackupFiles, BackupShelf
from rra.adapters.persistence.restore import FileBackupRestore
from rra.adapters.runs.archive import TarRunArchive
from rra.application.usecases.maintain_db import BackupDatabase, FeatureArchive, RestoreBackup
from tests.fakes_files import MemoryShelf

NOW = "rra-20261219-033000"
OLD = [f"rra-202612{day}-033000" for day in range(11, 19)]  # 8벌
PHOTO = "local/runs/r1/a.jpg"


class Db:
    async def reindex(self):
        return {}

    async def backup(self, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(out)
        conn.execute("CREATE TABLE documents (id TEXT)")
        conn.execute("INSERT INTO documents VALUES ('d1')")
        conn.commit()
        conn.close()
        out.chmod(0o600)  # 진짜 저장소가 한다
        return out


class Photos:
    def __init__(self, root):
        self.root = root

    def backup_files(self):
        return [(PHOTO, self.root / PHOTO), ("../밖.jpg", self.root / PHOTO)]


def put(path: Path, body: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def world(root: Path) -> BackupDatabase:
    put(root / "runs/local/r1/state.json", "{}")
    put(root / "photos" / PHOTO, "jpg")
    put(root / "notifications/a.json", "[]")
    put(root / "feedback/b.json", "{}")
    return BackupDatabase(
        Db(),
        shelf=BackupShelf(),
        clock=lambda: datetime(2026, 12, 19, 3, 30),
        extra_files=[put(root / "templates/form.hwpx", "form"), root / "templates/none.hwpx"],
        photos=Photos(root / "photos"),
        runs=TarRunArchive(root / "runs"),
        notifications=TarRunArchive(root / "notifications"),
        feature_archives={"feedback": FeatureArchive(TarRunArchive(root / "feedback"), "feedback")},
        files=BackupFiles(),
    )


def old_copies(folder: Path) -> None:
    for name in OLD:
        folder.mkdir(exist_ok=True)
        sqlite3.connect(folder / f"{name}.sqlite").execute("CREATE TABLE t (x)").connection.close()
        put(folder / f"{name}.templates.form.hwpx")
        put(folder / f"photos/z/{name}.jpg")
        rows = [{"path": f"z/{name}.jpg", "bytes": 1}]
        put(folder / f"{name}.photos.json", json.dumps({"files": rows}))


def seen(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): f"{stat.S_IMODE(p.stat().st_mode):o}"
        for p in sorted(folder.rglob("*"))
    }


MADE = {
    f"{NOW}.feedback.tar.gz": "600",
    f"{NOW}.notifications.tar.gz": "600",
    f"{NOW}.photos.json": "600",
    f"{NOW}.runs.tar.gz": "600",
    f"{NOW}.sqlite": "600",
    f"{NOW}.templates.form.hwpx": "600",
    "photos": "700",
    "photos/local": "700",
    "photos/local/runs": "700",
    "photos/local/runs/r1": "700",
    f"photos/{PHOTO}": "600",
}


async def test_backup_makes_exactly_these_files(tmp_path):
    folder = tmp_path / "bk"
    report = await world(tmp_path / "live")(folder, keep=7)
    files = seen(folder)
    assert files.pop(".backup.lock", "600") == "600"
    assert files == MADE
    assert report.path == folder / f"{NOW}.sqlite" and report.whole
    assert [p.name for p in report.extras] == [
        f"{NOW}.templates.form.hwpx",
        f"{NOW}.photos.json",
        f"{NOW}.runs.tar.gz",
        f"{NOW}.notifications.tar.gz",
        f"{NOW}.feedback.tar.gz",
    ]
    assert report.photos == {"copied": 1, "files": 1}  # 지운 사본이 없으면 창고 정리도 없다
    listing = (folder / f"{NOW}.photos.json").read_text(encoding="utf-8")
    assert listing == '{"files": [{"path": "local/runs/r1/a.jpg", "bytes": 3}]}'
    with tarfile.open(folder / f"{NOW}.runs.tar.gz") as tar:
        assert [m.name for m in tar if m.isfile()] == ["local/r1/state.json"]
    assert (folder / f"{NOW}.templates.form.hwpx").read_text() == "form"


async def test_keeping_seven_removes_the_oldest_with_everything_beside_them(tmp_path):
    folder = tmp_path / "bk"
    old_copies(folder)
    put(folder / "rra-손으로.sqlite")
    put(folder / "photos/z/주인없음.jpg")
    report = await world(tmp_path / "live")(folder, keep=7)
    gone = OLD[:2]
    assert [p.stem for p in report.removed] == gone
    assert [p.stem for p in report.kept] == [*OLD[2:], NOW]
    assert report.photos == {"copied": 1, "files": 1, "pruned": 3}
    left = seen(folder)
    assert not any(name in path for path in left for name in gone)
    assert "rra-손으로.sqlite" in left and "photos/z/주인없음.jpg" not in left
    assert all(f"photos/z/{name}.jpg" in left for name in OLD[2:])


async def test_unreadable_listing_removes_no_photo(tmp_path):
    folder = tmp_path / "bk"
    old_copies(folder)
    put(folder / f"{OLD[5]}.photos.json", "{")
    report = await world(tmp_path / "live")(folder, keep=7)
    assert len(report.removed) == 2 and report.photos["pruned"] == 0
    assert (folder / f"photos/z/{OLD[0]}.jpg").exists()


async def test_full_disk_leaves_no_named_copy_and_keeps_the_old_ones(tmp_path, monkeypatch):
    folder = tmp_path / "bk"
    old_copies(folder)
    before = set(seen(folder))
    backup = world(tmp_path / "live")

    def full(_self, _listing, _rows):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(BackupShelf, "write_listing", full)
    with pytest.raises(OSError, match="No space"):
        await backup(folder, keep=7)
    after = set(seen(folder))
    assert before <= after and not any(p.endswith(".sqlite") for p in after - before)


async def test_restore_puts_everything_back(tmp_path):
    await world(tmp_path / "live")(tmp_path / "bk", keep=7)
    to = tmp_path / "to"
    restore = RestoreBackup(
        FileBackupRestore(),
        TarRunArchive(tmp_path / "x"),
        notifications=TarRunArchive(tmp_path / "x"),
        feature_archives={"feedback": FeatureArchive(TarRunArchive(tmp_path / "x"), "feedback")},
    )
    report = restore(tmp_path / f"bk/{NOW}.sqlite", to)
    assert report.complete and report.tables == {"documents": 1}
    assert report.photos == {
        "files": 1,
        "bytes": 3,
        "missing": 0,
        "short": 0,
        "larger": 0,
        "damaged": 0,
    }
    files = {k: v for k, v in seen(to).items() if (to / k).is_file()}
    assert files == {
        "data/feedback/b.json": "600",
        "data/notifications/a.json": "600",
        f"data/photos/{PHOTO}": "600",
        "data/rra.sqlite": "600",
        "extras/templates.form.hwpx": "600",
        "runs/local/r1/state.json": "600",
    }


async def test_order_and_choice_need_no_disk():
    """유스케이스에는 차례와 판단만 — 디스크 없이 돈다."""
    folder = Path("/없는/bk")
    live = Path("/없는/live/photos") / PHOTO
    shelf = MemoryShelf({live: b"jpg", Path("/없는/t/f.hwpx"): b"f"})
    for name in OLD:
        shelf.files[folder / f"{name}.sqlite"] = b"db"
        shelf.files[folder / f"photos/z/{name}.jpg"] = b"z"
        shelf.write_listing(folder / f"{name}.photos.json", [(f"z/{name}.jpg", 1)])

    class MemoryDb:
        async def backup(self, out):
            shelf.log.append(f"db {out.name}")
            shelf.files[out] = b"db"
            return out

    shelf.log.clear()
    backup = BackupDatabase(
        MemoryDb(),
        shelf=shelf,
        clock=lambda: datetime(2026, 12, 19, 3, 30),
        extra_files=[Path("/없는/t/f.hwpx")],
        photos=Photos(Path("/없는/live/photos")),
        before=lambda: shelf.log.append("before"),
    )
    report = await backup(folder, keep=7)
    assert shelf.log == [
        "before",
        f"db {NOW}.sqlite",
        f"add {NOW}.t.f.hwpx",
        f"list {NOW}.photos.json",
        f"remove {OLD[0]}.sqlite",
        f"remove {OLD[1]}.sqlite",
    ]
    assert report.photos["pruned"] == 2 and folder / f"photos/{PHOTO}" in shelf.files


def restorer(tmp_path) -> RestoreBackup:
    return RestoreBackup(FileBackupRestore(), TarRunArchive(tmp_path / "x"))


@pytest.mark.parametrize("change", ["missing", "short", "link"])
async def test_restore_counts_photos_that_are_not_the_listed_file(tmp_path, change):
    """없거나 링크로 바뀐 것, 목록보다 작은(끊긴) 것은 되살리지 않고 따로 센다. 복원은 계속한다."""
    await world(tmp_path / "live")(tmp_path / "bk", keep=7)
    stored = tmp_path / "bk/photos" / PHOTO
    stored.unlink()
    if change == "short":
        stored.write_bytes(b"j")
    if change == "link":  # 크기는 같다
        stored.symlink_to(put(tmp_path / "other.jpg", "jpg"))
    report = restorer(tmp_path)(tmp_path / f"bk/{NOW}.sqlite", tmp_path / "to")
    seen_as = "short" if change == "short" else "missing"
    none = {"files": 0, "bytes": 0, "missing": 0, "short": 0, "larger": 0, "damaged": 0}
    assert report.photos == {**none, seen_as: 1}
    assert report.runs and not report.complete
    assert not (tmp_path / "to/data/photos" / PHOTO).exists()


async def test_photo_torn_by_an_older_backup_is_repaired_and_every_copy_restores_it(tmp_path):
    """옛 코드가 끊긴 채 두고 그 크기를 목록에 적은 사진 — 다음 백업이 고치고, 새 사본은 물론 옛
    사본에서도 온전한 사진이 되살아난다."""
    folder = tmp_path / "bk"
    put(folder / "photos" / PHOTO, "j")
    sqlite3.connect(folder / f"{OLD[-1]}.sqlite").execute("CREATE TABLE t (x)").connection.close()
    rows = [{"path": PHOTO, "bytes": 1}]
    put(folder / f"{OLD[-1]}.photos.json", json.dumps({"files": rows}))
    report = await world(tmp_path / "live")(folder, keep=7)
    assert report.photos == {"copied": 1, "files": 1}
    for name, larger in ((NOW, 0), (OLD[-1], 1)):
        back = restorer(tmp_path)(folder / f"{name}.sqlite", tmp_path / name)
        assert back.photos == {
            "files": 1,
            "bytes": 3,
            "missing": 0,
            "short": 0,
            "larger": larger,
            "damaged": 0,
        }
        assert (tmp_path / name / "data/photos" / PHOTO).read_text() == "jpg"


async def test_restore_ignores_side_files_that_are_links_or_folders(tmp_path):
    folder = tmp_path / "bk"
    await world(tmp_path / "live")(folder, keep=7)
    (folder / f"{NOW}.runs.tar.gz").rename(tmp_path / "runs.tar.gz")
    (folder / f"{NOW}.runs.tar.gz").symlink_to(tmp_path / "runs.tar.gz")
    (folder / f"{NOW}.templates.form.hwpx").unlink()
    (folder / f"{NOW}.templates.form.hwpx").mkdir()
    report = restorer(tmp_path)(folder / f"{NOW}.sqlite", tmp_path / "to")
    assert report.runs == {} and not (tmp_path / "to/runs").exists()
    assert not any("templates" in p.name for p in report.extras)


def test_restore_port_answers_about_files(tmp_path):
    files = FileBackupRestore()
    put(tmp_path / "b", "abc")
    (tmp_path / "a").symlink_to(tmp_path / "b")
    (tmp_path / "c").mkdir()
    assert files.names(tmp_path) == ["a", "b", "c"]
    assert files.size_of(tmp_path / "b") == 3
    assert [files.size_of(tmp_path / n) for n in ("a", "c", "none")] == [None] * 3
    assert files.has_file(tmp_path / "a") and not files.has_file(tmp_path / "c")


@pytest.mark.parametrize(
    ("body", "seen_as", "back"),
    [
        ("jpg", "ok", True),
        ("j", "short", False),
        ("jpX", "damaged", True),
        ("jpg??", "damaged", True),
    ],
)
async def test_restore_checks_each_photo_against_its_record(tmp_path, body, seen_as, back):
    """목록이 반쪽 크기를 적었어도 사진 옆 기록으로 알아본다 — 원본이 없어진 뒤에도."""
    folder = tmp_path / "bk"
    await world(tmp_path / "live")(folder, keep=7)
    put(folder / "photos" / PHOTO, body)
    truth = {"bytes": 3, "sha256": hashlib.sha256(b"jpg").hexdigest()}
    put((folder / "photos" / PHOTO).with_suffix(".json"), json.dumps(truth))
    rows = [{"path": PHOTO, "bytes": len(body)}]
    put(folder / f"{NOW}.photos.json", json.dumps({"files": rows}))
    report = restorer(tmp_path)(folder / f"{NOW}.sqlite", tmp_path / "to")
    assert report.photos["files"] == int(back) and report.complete == (seen_as == "ok")
    counted = {k: v for k, v in report.photos.items() if k not in ("files", "bytes")}
    states = {"missing": 0, "short": 0, "larger": 0, "damaged": 0}
    assert counted == states | ({seen_as: 1} if seen_as != "ok" else {})
    assert (tmp_path / "to/data/photos" / PHOTO).exists() == back


async def test_backup_counts_photos_that_match_no_record(tmp_path):
    folder, live = tmp_path / "bk", tmp_path / "live"
    backup = world(live)
    truth = {"bytes": 9, "sha256": "a" * 64}
    put((live / "photos" / PHOTO).with_suffix(".json"), json.dumps(truth))
    assert (await backup(folder, keep=7)).photos == {"copied": 1, "files": 1, "doubtful": 1}


def test_restore_reads_no_link_and_no_huge_record(tmp_path):
    files = FileBackupRestore()
    put(tmp_path / "a", "{}")
    put(tmp_path / "big", "x" * (64 * 1024 + 1))
    (tmp_path / "link").symlink_to(tmp_path / "a")
    assert files.read_record(tmp_path / "a") == b"{}"
    assert [files.read_record(tmp_path / n) for n in ("big", "link", "none")] == [None] * 3
    with pytest.raises(OSError):
        files.sha256_of(tmp_path / "link")
