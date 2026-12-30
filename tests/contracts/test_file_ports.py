"""파일 포트 계약 (ADR 0139) — 진짜 어댑터와 가짜가 같은 시험을 지난다."""

import fcntl
import json
import os
import signal
import stat
import tempfile
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest

from rra.adapters.backup import BackupShelf
from rra.adapters.backup import shelf as shelf_module
from rra.adapters.photos.spool import PhotoSpool
from rra.adapters.strategy import StrategyFiles
from rra.application.ports.maintenance import BackupShelfPort
from rra.application.ports.photos import PhotoSpoolPort
from rra.application.ports.strategy_files import StrategyFilesPort
from tests.fakes_files import FakeSpool, MemoryShelf, MemoryStrategyFiles

OLD, NEW = "rra-20261201-033000", "rra-20261202-033000"


@pytest.fixture
def no_waiting():
    """잠금을 기다리다 끝없이 멈추면 10초에 실패로 끝낸다."""

    def stop(*_):
        pytest.fail("잠금을 기다리고 있다")

    before = signal.signal(signal.SIGALRM, stop)
    signal.alarm(10)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, before)


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def real_shelf(files):
    for path, body in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    return BackupShelf(), lambda path: path.read_bytes() if path.is_file() else None


def fake_shelf(files):
    shelf = MemoryShelf(files)
    return shelf, shelf.files.get


@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_copies_and_side_files(tmp_path, make):
    names = [f"{OLD}.sqlite", f"{NEW}.sqlite", "other-20261201-033000.sqlite", "rra.sqlite"]
    files = {tmp_path / n: b"db" for n in names}
    files |= {tmp_path / f"{OLD}.runs.tar.gz": b"r", tmp_path / "in/form.hwpx": b"form"}
    shelf, read = make(files)
    assert isinstance(shelf, BackupShelfPort)
    assert sorted(p.name for p in shelf.copies(tmp_path, "rra")) == names[:2]
    side = tmp_path / f"{OLD}.templates.form.hwpx"
    assert shelf.add_file(tmp_path / "in/form.hwpx", side) and read(side) == b"form"
    assert not shelf.add_file(tmp_path / "in/none", tmp_path / "none")
    assert read(tmp_path / "none") is None
    shelf.remove_copy(tmp_path / f"{OLD}.sqlite")
    left = [p.name for p in files if read(p) is not None]
    assert left == [*names[1:], "form.hwpx"] and read(side) is None


@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_photo_store(tmp_path, make):
    store = tmp_path / "bk/photos"
    shelf, read = make({tmp_path / "live/a.jpg": b"aaa", tmp_path / "bk/x": b""})
    assert not shelf.has_store(store) and shelf.listed_photos(tmp_path / "bk") == set()
    shelf.open_store(store)
    shelf.open_store(store)
    assert shelf.has_store(store) and shelf.stored_photos(store) == []
    assert shelf.add_photo(store, "u/runs/r/b.jpg", tmp_path / "live/a.jpg")[:2] == (True, 3)
    assert shelf.add_photo(store, "u/runs/r/a.jpg", tmp_path / "live/a.jpg")[:2] == (True, 3)
    # 이미 있는 것은 다시 복사하지 않는다 (사진 파일은 바뀌지 않는다)
    assert shelf.add_photo(store, "u/runs/r/a.jpg", tmp_path / "bk/x")[:2] == (False, 3)
    assert shelf.stored_photos(store) == ["u/runs/r/a.jpg", "u/runs/r/b.jpg"]
    shelf.write_listing(tmp_path / f"bk/{OLD}.photos.json", [("u/runs/r/a.jpg", 3)])
    shelf.write_listing(tmp_path / f"bk/{NEW}.photos.json", [("u/runs/r/c.jpg", 1)])
    assert shelf.listed_photos(tmp_path / "bk") == {"u/runs/r/a.jpg", "u/runs/r/c.jpg"}
    assert shelf.remove_photo(store, "u/runs/r/b.jpg") and not shelf.remove_photo(store, "none")
    assert read(store / "u/runs/r/b.jpg") is None and read(store / "u/runs/r/a.jpg") == b"aaa"


def test_shelf_keeps_files_private(tmp_path):
    """폴더 700·파일 600 — 미리 있던 창고 폴더도 700 으로 좁힌다. 목록의 꼴은 옛 코드와 같다."""
    shelf, store = BackupShelf(), tmp_path / "photos"
    store.mkdir(mode=0o755)
    os.chmod(store, 0o755)  # noqa: S103 — 좁히는 것을 본다
    src = tmp_path / "src.jpg"
    src.write_bytes(b"abc")
    os.chmod(src, 0o644)
    shelf.open_store(store)
    shelf.add_photo(store, "u/runs/r/a.jpg", src)
    shelf.add_file(src, tmp_path / "side")
    shelf.write_listing(tmp_path / "x.photos.json", [("u/runs/r/사진.jpg", 3)])
    folders = [store, store / "u", store / "u/runs", store / "u/runs/r"]
    assert [mode(f) for f in folders] == [0o700] * 4
    files = [store / "u/runs/r/a.jpg", tmp_path / "side", tmp_path / "x.photos.json"]
    assert [mode(f) for f in files] == [0o600] * 3
    text = (tmp_path / "x.photos.json").read_text(encoding="utf-8")
    assert text == '{"files": [{"path": "u/runs/r/사진.jpg", "bytes": 3}]}'


@pytest.mark.parametrize("text", ["{", "[1]", "\xff"])
def test_one_unreadable_listing_makes_the_whole_answer_unknown(tmp_path, text):
    (tmp_path / "a.photos.json").write_text(json.dumps({"files": [{"path": "p"}, 3]}))
    assert BackupShelf().listed_photos(tmp_path) == {"p"}
    (tmp_path / "b.photos.json").write_bytes(text.encode("latin-1"))
    assert BackupShelf().listed_photos(tmp_path) is None


def test_removing_a_copy_leaves_folders_and_neighbours(tmp_path):
    for name in (f"{OLD}.sqlite", f"{OLD}.x.json", f"{NEW}.x.json"):
        (tmp_path / name).write_text("x")
    (tmp_path / f"{OLD}.folder").mkdir()
    (tmp_path / f"{NEW}.sqlite").mkdir()  # 폴더는 사본이 아니다
    shelf = BackupShelf()
    assert [p.name for p in shelf.copies(tmp_path, "rra")] == [f"{OLD}.sqlite"]
    shelf.remove_copy(tmp_path / f"{OLD}.sqlite")
    left = [f"{OLD}.folder", f"{NEW}.sqlite", f"{NEW}.x.json"]
    assert sorted(p.name for p in tmp_path.iterdir()) == left


def real_strategy(files):
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    return StrategyFiles(), lambda path: path.read_text(encoding="utf-8")


def fake_strategy(files):
    fake = MemoryStrategyFiles(files)
    return fake, fake.files.__getitem__


@pytest.mark.parametrize("make", [real_strategy, fake_strategy])
def test_strategy_files(tmp_path, make):
    draft, empty = tmp_path / "가.yaml", tmp_path / "empty.yaml"
    files, read = make({draft: "# 설명\nname: 안전\n", empty: ""})
    assert isinstance(files, StrategyFilesPort)
    assert files.has_file(draft) and not files.has_file(tmp_path / "none")
    assert files.read(draft) == {"name": "안전"} and files.read(empty) is None
    files.copy(draft, tmp_path / "b.yaml")
    files.write(draft, "x: 1\n")
    assert read(tmp_path / "b.yaml") == "# 설명\nname: 안전\n" and read(draft) == "x: 1\n"


@pytest.mark.parametrize(
    "make",
    [lambda path: PhotoSpool(path / "photos/tmp"), lambda _p: PhotoSpool(), lambda _p: FakeSpool()],
)
def test_spool(tmp_path, make):
    spool = make(tmp_path)
    assert isinstance(spool, PhotoSpoolPort)
    with spool.take() as f:
        f.write(b"abc")
        assert os.pread(f.fileno(), 10, 0) == b"abc"  # 버퍼 없이 바로 — 자식이 fd 로 읽는다
    assert f.closed
    folder = tmp_path / "photos/tmp"
    if folder.exists():
        assert mode(folder) == mode(folder.parent) == 0o700 and list(folder.iterdir()) == []


def test_spool_narrows_folders_that_were_already_there(tmp_path):
    folder = tmp_path / "photos/tmp"
    folder.mkdir(parents=True)
    for place in (folder.parent, folder):
        os.chmod(place, 0o755)  # noqa: S103 — 좁히는 것을 본다
    PhotoSpool(folder).take().close()
    assert mode(folder) == mode(folder.parent) == 0o700


@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_a_torn_photo_is_copied_again_but_never_a_better_one(tmp_path, make):
    """끊긴 것(원본보다 작음)만 다시 복사한다. 원본이 없어졌거나 더 작으면(상함) 창고 것을 둔다."""
    store, live = tmp_path / "bk/photos", tmp_path / "live"
    shelf, read = make(
        {
            store / "torn.jpg": b"ab",
            live / "torn.jpg": b"abcdef",
            store / "gone.jpg": b"gone",
            store / "good.jpg": b"abcdef",
            live / "good.jpg": b"",
        }
    )
    shelf.open_store(store)
    assert shelf.add_photo(store, "torn.jpg", live / "torn.jpg")[:2] == (True, 6)
    assert shelf.add_photo(store, "gone.jpg", live / "gone.jpg")[:2] == (False, 4)
    assert shelf.add_photo(store, "good.jpg", live / "good.jpg")[:2] == (False, 6)
    left = [read(store / f"{name}.jpg") for name in ("torn", "gone", "good")]
    assert left == [b"abcdef", b"gone", b"abcdef"]


def test_interrupted_copy_never_takes_the_name(tmp_path, monkeypatch):
    """꽉 찬 디스크 — 제 이름으로 남는 것이 없고, 있던 끊긴 사진도 그대로다."""
    shelf, read = real_shelf({tmp_path / "live.jpg": b"abcdef", tmp_path / "photos/old.jpg": b"a"})

    def full(_src, out):
        out.write(b"abc")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(shelf_module.shutil, "copyfileobj", full)
    for name in ("new.jpg", "old.jpg"):
        with pytest.raises(OSError, match="No space"):
            shelf.add_photo(tmp_path / "photos", name, tmp_path / "live.jpg")
    assert [p.name for p in (tmp_path / "photos").iterdir()] == ["old.jpg"]
    assert read(tmp_path / "photos/old.jpg") == b"a"


def test_photo_is_on_disk_before_it_gets_its_name(tmp_path, monkeypatch):
    shelf, _read = real_shelf({tmp_path / "live.jpg": b"abcdef", tmp_path / "photos/x": b""})
    steps, sync, name = [], os.fsync, os.replace

    def fsync(fd):
        steps.append(("sync", os.fstat(fd).st_size))
        sync(fd)

    def give_name(src, dest):
        steps.append(("name", os.stat(src).st_size))
        assert os.path.dirname(src) == str(tmp_path / "photos")  # 같은 디스크라 이름만 바뀐다
        with open(src, "rb") as other, pytest.raises(BlockingIOError):  # 쓰는 동안 잠겨 있다
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        name(src, dest)

    monkeypatch.setattr(shelf_module.os, "fsync", fsync)
    monkeypatch.setattr(shelf_module.os, "replace", give_name)
    shelf.add_photo(tmp_path / "photos", "a.jpg", tmp_path / "live.jpg")
    assert steps == [("sync", 6), ("name", 6)]


def test_next_backup_clears_only_dead_pieces_of_its_own(tmp_path, no_waiting):
    store = tmp_path / "photos"
    dead, alive = ".a.jpg.abcd1234.copying", ".b.jpg.abcd1234.copying"
    others = ["a.jpg.copying", ".b.copying", ".c.jpg.abcd1234.part", "d.jpg"]
    real_shelf({store / f"u/runs/r/{n}": b"x" for n in (dead, alive, *others)})
    outside = tmp_path / "outside"
    outside.write_bytes(b"x")
    link = store / ".c.jpg.abcd1234.copying"
    link.symlink_to(outside)
    now = datetime.now(UTC)
    BackupShelf(clock=lambda: now).open_store(store)  # 방금 생긴 것 — 아직 잠그기 전일 수 있다
    assert (store / "u/runs/r" / dead).exists()
    shelf = BackupShelf(clock=lambda: now + timedelta(minutes=2))
    with (store / "u/runs/r" / alive).open("rb") as f:  # 다른 백업이 쓰는 중
        fcntl.flock(f, fcntl.LOCK_EX)
        shelf.open_store(store)
        left = {p.name for p in (store / "u/runs/r").iterdir()}
    assert left == {alive, *others} and link.is_symlink() and outside.exists()
    assert not any(path.endswith(alive) for path in shelf.stored_photos(store))
    shelf.open_store(store)
    assert not (store / "u/runs/r" / alive).exists()


def test_spool_file_lives_in_the_data_folder(tmp_path, monkeypatch):
    """시스템 임시 폴더가 아니라 데이터 폴더 안(같은 디스크)에 생긴다."""
    asked = []
    real = tempfile.TemporaryFile

    def make(**kw):
        asked.append(kw["dir"])
        return real(**kw)

    monkeypatch.setattr(tempfile, "TemporaryFile", make)
    PhotoSpool(tmp_path / "photos/tmp").take().close()
    assert asked == [tmp_path / "photos/tmp"]


def record(body: bytes) -> bytes:
    return json.dumps({"bytes": len(body), "sha256": sha256(body).hexdigest()}).encode()


GOOD = b"abcdef"
ACTIONS = {  # 창고 것, 원본, 기록 → 창고에 남는 것, 복사했는가, 알리는가
    "torn": (b"abc", GOOD, GOOD, GOOD, True, False),
    "source_grew": (GOOD, b"abcdef??", GOOD, GOOD, False, False),
    "source_shrank": (GOOD, b"ab", GOOD, GOOD, False, False),
    "stored_grew": (b"abcdef??", GOOD, GOOD, GOOD, True, False),
    "both_wrong": (b"abc", b"abcdef??", GOOD, b"abc", False, True),
    "both_torn_alike": (b"abc", b"xyz", GOOD, b"abc", False, True),
    "same_size_is_not_read": (b"abcdeX", GOOD, GOOD, b"abcdeX", False, False),
    "source_gone_torn": (b"abc", None, GOOD, b"abc", False, True),
    "source_gone_whole": (GOOD, None, GOOD, GOOD, False, False),
    "new_from_a_bad_source": (None, b"abc", GOOD, b"abc", True, True),
    "no_record": (b"abc", GOOD, None, GOOD, True, False),
}


@pytest.mark.parametrize("beside", ["live", "bk/photos"])
@pytest.mark.parametrize("case", ACTIONS)
@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_the_record_beside_a_photo_decides(tmp_path, make, case, beside):
    """창고 것이 기록과 맞으면 덮지 않고, 원본이 맞을 때만 덮는다. 둘 다 아니면 두고 알린다."""
    stored, source, truth, left, copied, doubtful = ACTIONS[case]
    store, live = tmp_path / "bk/photos", tmp_path / "live"
    given = {
        store / "a.jpg": stored,
        live / "a.jpg": source,
        tmp_path / beside / "a.json": truth and record(truth),
    }
    if beside != "live":  # 원본의 기록이 깨졌으면 창고의 기록을 본다
        given[live / "a.json"] = b"{"
    shelf, read = make({path: body for path, body in given.items() if body is not None})
    store.parent.mkdir(exist_ok=True)
    shelf.open_store(store)
    assert shelf.add_photo(store, "a.jpg", live / "a.jpg") == (copied, len(left), doubtful)
    assert read(store / "a.jpg") == left


def test_photos_of_the_same_size_are_never_read(tmp_path, monkeypatch):
    """날마다 모든 사진의 지문을 셈하지 않는다."""
    shelf, _read = real_shelf(
        {
            tmp_path / "photos/a.jpg": GOOD,
            tmp_path / "live/a.jpg": GOOD,
            tmp_path / "live/a.json": record(GOOD),
        }
    )
    monkeypatch.setattr(shelf_module.hashlib, "file_digest", lambda *_: pytest.fail("읽었다"))
    kept = shelf.add_photo(tmp_path / "photos", "a.jpg", tmp_path / "live/a.jpg")
    assert kept == (False, 6, False)


RECORDS = {  # 창고 기록, 원본 기록 → 창고에 남는 것, 복사했는가, 알리는가
    "source_broke_longer": (record(GOOD), b"{" * 500, record(GOOD), False, True),
    "source_broke_shorter": (record(GOOD), b"{", record(GOOD), False, True),
    "stored_torn": (record(GOOD)[:20], record(GOOD), record(GOOD), True, False),
    "stored_broke_longer": (b"{" * 500, record(GOOD), record(GOOD), True, False),
    "both_broken": (b"{", b"{{{", b"{{{", True, False),
    "same_meaning": (record(GOOD), record(GOOD) + b"\n", record(GOOD), False, False),
    "source_gone": (record(GOOD), None, record(GOOD), False, False),
}


@pytest.mark.parametrize("case", RECORDS)
@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_a_readable_stored_record_is_never_overwritten(tmp_path, make, case):
    stored, source, left, copied, doubtful = RECORDS[case]
    store, live = tmp_path / "bk/photos", tmp_path / "live"
    given = {store / "a.json": stored, live / "a.json": source}
    shelf, read = make({path: body for path, body in given.items() if body is not None})
    shelf.open_store(store)
    kept = shelf.add_photo(store, "a.json", live / "a.json")
    assert kept == (copied, len(left), doubtful) and read(store / "a.json") == left


@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_whole_photo_survives_a_broken_source_night_after_night(tmp_path, make):
    """원본의 사진과 기록이 함께 상했다 — 전에는 첫날 기록이, 이튿날 사진이 덮였다."""
    store, live = tmp_path / "bk/photos", tmp_path / "live"
    files = {store / "a.jpg": GOOD, store / "a.json": record(GOOD)}
    shelf, read = make(files | {live / "a.jpg": GOOD * 2, live / "a.json": b"?" * 500})
    shelf.open_store(store)
    for _ in range(3):
        for name in ("a.jpg", "a.json"):
            shelf.add_photo(store, name, live / name)
    assert read(store / "a.jpg") == GOOD and read(store / "a.json") == record(GOOD)


@pytest.mark.parametrize("make", [real_shelf, fake_shelf])
def test_doubtful_count_is_left_for_the_app(tmp_path, make):
    shelf, read = make({tmp_path / "x": b""})
    note = tmp_path / ".photo-check.json"
    shelf.note_doubtful(tmp_path, 0)
    assert read(note) is None  # 문제가 없으면 파일도 없다
    for count in (2, 0):
        shelf.note_doubtful(tmp_path, count)
        assert json.loads(read(note)) == {"doubtful": count}


def test_doubtful_note_never_breaks_a_backup(tmp_path):
    shelf = BackupShelf()
    shelf.note_doubtful(tmp_path / "none", 1)
    shelf.note_doubtful(tmp_path, 1)
    assert mode(tmp_path / ".photo-check.json") == 0o600
