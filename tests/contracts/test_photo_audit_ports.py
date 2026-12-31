"""주간 사진 점검 포트 계약 (ADR 0144) — 진짜 어댑터와 가짜가 같은 시험을 지난다."""

import inspect
import json
import os
from datetime import date, datetime
from hashlib import sha256

import pytest

from rra.adapters.backup import FilePhotoAuditState, PhotoAuditReader
from rra.application.ports import photo_audit as ports
from rra.domain.rules.backup_archive import PhotoRecord
from rra.domain.rules.photo_audit import UNREADABLE, PhotoAuditState, Side
from tests.fakes_photo_audit import FakePhotoAudit, MemoryPhotoAuditState

RUN = "20261230010203-0a1b2c3d"
A, B, C = (f"staff-a/runs/{RUN}/{c * 32}" for c in "abc")
BODY = b"photo-bytes" * 7
SEEN = PhotoRecord(len(BODY), sha256(BODY).hexdigest())
CARD = json.dumps({"id": "x", "bytes": SEEN.bytes, "sha256": SEEN.sha256}).encode()
LIVE = {
    f"{A}.jpg": BODY,
    f"{A}.json": CARD,
    f"{B}.png": BODY[:-1],
    f"{B}.json": b"{",
    f"staff-a/staging/{'d' * 32}.jpg": BODY,
    f"staff-a/runs/{RUN}/.{'e' * 32}.jpg.abcd1234.copying": b"x",
}
STORE = {f"{A}.jpg": BODY, f"{C}.json": CARD, "photos.txt": b""}  # C 는 기록만


def put(root, files):
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(body)


def listing(folder, name, rels):
    rows = [{"path": rel, "bytes": 1} for rel in rels]
    put(folder, {f"{name}.photos.json": json.dumps({"files": rows}).encode()})


def real(path, live, store, listed, doubtful):
    put(path / "photos", live)
    put(path / "bk/photos", store)
    listing(path / "bk", "rra-1", listed[:1])
    listing(path / "bk", "rra-2", listed[1:])
    put(path / "bk", {"rra-3.photos.json": b"{", "rra-4.photos.json": b"[1]"})
    if doubtful:
        put(path / "bk", {".photo-check.json": json.dumps({"doubtful": doubtful}).encode()})
    return PhotoAuditReader(path / "photos", path / "bk", chunk=16)


def fake(_path, live, store, listed, doubtful):
    return FakePhotoAudit(live, store, listed, doubtful)


@pytest.mark.parametrize("make", [real, fake])
async def test_photos(tmp_path, make):
    port = make(tmp_path, LIVE, STORE, [f"{A}.jpg", f"{C}.jpg", f"{B}.json"], 2)
    if make is fake:
        port.broken_lists = 2
    assert isinstance(port, ports.PhotoAuditPort)
    assert await port.places() == ([A, B, C], {A, C}, 1, True, 2, True)
    assert await port.look(A) == (Side(SEEN, SEEN, True), Side(SEEN))
    short = PhotoRecord(SEEN.bytes - 1, sha256(BODY[:-1]).hexdigest())
    assert await port.look(B) == (Side(short, None, True), Side())
    assert await port.look(C) == (Side(), Side(None, SEEN, True))
    assert await port.daily_doubtful() == 2


def test_ports_have_no_way_to_change_photos():
    methods = {n for n, _ in inspect.getmembers(ports.PhotoAuditPort, inspect.isfunction)}
    assert {n for n in methods if not n.startswith("_")} == {"places", "look", "daily_doubtful"}


def snapshot(root):
    rows = ((p, p.lstat()) for p in sorted(root.rglob("*")))
    return [(str(p), s.st_mode, s.st_size, s.st_mtime_ns, s.st_ino) for p, s in rows]


async def test_real_reader_changes_nothing_and_follows_no_links(tmp_path):
    port = real(tmp_path, LIVE, STORE, [f"{A}.jpg"], 0)
    (tmp_path / "secret").write_bytes(BODY)
    (tmp_path / f"photos/{C}.jpg").symlink_to(tmp_path / "secret")
    (tmp_path / "photos/linked").symlink_to(tmp_path / "photos/staff-a")
    before = snapshot(tmp_path)
    keys = (await port.places()).keys
    assert keys == [A, B, C]
    assert [await port.look(k) for k in keys][2] == (Side(UNREADABLE), Side(None, SEEN, True))
    assert snapshot(tmp_path) == before


async def test_without_the_backup_side_only_the_source_is_read(tmp_path):
    """자동 백업이 꺼져 있을 때 (ADR 0154) — 폴더가 있어도 열지 않는다."""
    listed = [f"{A}.jpg", f"{C}.jpg"]
    real(tmp_path, LIVE, STORE, listed, 2)
    for port in (
        PhotoAuditReader(tmp_path / "photos", None, chunk=16),
        FakePhotoAudit(LIVE, STORE, listed, 2, backed_up=False),
    ):
        assert await port.places() == ([A, B], set(), 0, True, 0, False)
        assert await port.look(A) == (Side(SEEN, SEEN, True), Side())
        assert await port.look(C) == (Side(), Side())
        assert await port.daily_doubtful() == 0


async def test_missing_folders_are_empty(tmp_path):
    real_port = PhotoAuditReader(tmp_path / "a", tmp_path / "b", chunk=16)
    for port in (real_port, FakePhotoAudit()):
        assert await port.places() == ([], set(), 0, False, 0, True)
        assert await port.daily_doubtful() == 0


@pytest.mark.skipif(os.geteuid() == 0, reason="root 는 권한을 보지 않는다")
async def test_unreadable_file_is_damage_but_unreadable_folder_is_trouble(tmp_path):
    port = real(tmp_path, LIVE, STORE, [], 0)
    (tmp_path / f"photos/{A}.jpg").chmod(0)
    (tmp_path / f"photos/{A}.json").chmod(0)
    assert (await port.look(A))[0] == Side(UNREADABLE, None, True)
    folder = tmp_path / "bk/photos/staff-a"
    folder.chmod(0)
    try:
        with pytest.raises(PermissionError):
            await port.places()
    finally:
        folder.chmod(0o700)


@pytest.mark.parametrize("make", [FilePhotoAuditState, lambda _path: MemoryPhotoAuditState()])
def test_state(tmp_path, make):
    store = make(tmp_path / "s/state.json")
    assert isinstance(store, ports.PhotoAuditStatePort) and store.load() == PhotoAuditState()
    state = PhotoAuditState(
        done_at=datetime(2027, 1, 3, 5), found={"both": 1}, failed_on=date(2027, 1, 2)
    )
    store.save(state)
    assert store.load() == state
