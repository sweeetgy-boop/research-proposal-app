"""파일 포트 계약 (ADR 0139) — 진짜 어댑터와 가짜가 같은 시험을 지난다."""

import json
import os
import stat

import pytest

from rra.adapters.backup import BackupShelf
from rra.adapters.photos.spool import PhotoSpool
from rra.adapters.strategy import StrategyFiles
from rra.application.ports.maintenance import BackupShelfPort
from rra.application.ports.photos import PhotoSpoolPort
from rra.application.ports.strategy_files import StrategyFilesPort
from tests.fakes_files import FakeSpool, MemoryShelf, MemoryStrategyFiles

OLD, NEW = "rra-20261201-033000", "rra-20261202-033000"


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
    assert shelf.add_photo(store, "u/runs/r/b.jpg", tmp_path / "live/a.jpg") == (True, 3)
    assert shelf.add_photo(store, "u/runs/r/a.jpg", tmp_path / "live/a.jpg") == (True, 3)
    # 이미 있는 것은 다시 복사하지 않는다 (사진 파일은 바뀌지 않는다)
    assert shelf.add_photo(store, "u/runs/r/a.jpg", tmp_path / "bk/x") == (False, 3)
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
