"""run 폴더 묶음 어댑터 (ADR 0087) — 묶기(링크·락 제외, 권한)·풀기(보안 B 거절)."""

import io
import os
import stat
import tarfile
from pathlib import Path

import pytest

from rra.adapters.runs.archive import TarRunArchive
from rra.application.ports import ArchiveRejected, RunArchivePort


def _runs(root: Path) -> Path:
    run = root / "local" / "r1"
    (run / "versions").mkdir(parents=True)
    (run / "state.json").write_text('{"status": "drafted"}')
    (run / "versions" / "draft_v1.json").write_text('{"photos": []}')
    (run / ".lock").write_text("")
    (run / ".state.json.ab12cd34.tmp").write_text("half")
    (root / ".generate.lock").write_text("")
    (root / "staff_a" / "r2").mkdir(parents=True)
    (root / "staff_a" / "r2" / "request.json").write_text("{}")
    return root


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_satisfies_port(tmp_path):
    assert isinstance(TarRunArchive(tmp_path), RunArchivePort)


def test_pack_and_unpack_round_trip_skips_locks_and_keeps_modes_private(tmp_path):
    root = _runs(tmp_path / "runs")
    archive = tmp_path / "bk" / "rra-x.runs.tar.gz"
    counts = TarRunArchive(root).pack(archive)
    assert counts == {"runs": 2, "files": 3, "bytes": counts["bytes"], "skipped": 3}
    assert _mode(archive) == 0o600
    with tarfile.open(archive) as tar:
        names = set(tar.getnames())
        assert all(m.uid == 0 and m.uname == "" for m in tar.getmembers())
    assert "local/r1/state.json" in names and "local/r1/.lock" not in names
    assert not any(n.endswith(".tmp") for n in names)

    out = tmp_path / "restored"
    got = TarRunArchive(out).unpack(archive, out)
    assert got == {"runs": 2, "files": 3, "bytes": counts["bytes"]}
    assert (out / "local/r1/versions/draft_v1.json").read_text() == '{"photos": []}'
    assert _mode(out / "local/r1/state.json") == 0o600
    assert _mode(out / "local/r1") == 0o700 and _mode(out) == 0o700


def test_pack_does_not_follow_symlinks(tmp_path):
    root = _runs(tmp_path / "runs")
    secret = tmp_path / "outside"
    secret.mkdir()
    (secret / "key.txt").write_text("do-not-copy")
    (root / "local" / "r1" / "link.txt").symlink_to(secret / "key.txt")
    (root / "local" / "linkdir").symlink_to(secret, target_is_directory=True)
    archive = tmp_path / "a.tar.gz"
    TarRunArchive(root).pack(archive)
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        assert not any("link" in n for n in names)
        assert all(tar.extractfile(m).read() != b"do-not-copy" for m in tar if m.isfile())


def test_pack_missing_root_gives_empty_archive_and_never_overwrites(tmp_path):
    archive = tmp_path / "a.tar.gz"
    assert TarRunArchive(tmp_path / "none").pack(archive)["files"] == 0
    with pytest.raises(FileExistsError):
        TarRunArchive(tmp_path / "none").pack(archive)


def _evil(tmp_path: Path, build) -> Path:
    path = tmp_path / "evil.tar.gz"
    with tarfile.open(path, "w:gz") as tar:
        build(tar)
    return path


def _file(tar, name: str, data: bytes = b"x"):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


@pytest.mark.parametrize(
    "build",
    [
        lambda t: _file(t, "../escape.txt"),
        lambda t: _file(t, "/abs/escape.txt"),
        lambda t: _file(t, "local/../../escape.txt"),
        lambda t: _file(t, "a\\b.txt"),
    ],
    ids=["dotdot", "absolute", "nested-dotdot", "backslash"],
)
def test_unpack_rejects_unsafe_names(tmp_path, build):
    archive = _evil(tmp_path, build)
    out = tmp_path / "out"
    with pytest.raises(ArchiveRejected) as err:
        TarRunArchive(out).unpack(archive, out)
    assert err.value.code == "unsafe_path"
    assert not (tmp_path / "escape.txt").exists()


def test_unpack_rejects_symlinks_and_hardlinks(tmp_path):
    def sym(tar):
        info = tarfile.TarInfo("local/r1/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tar.addfile(info)

    def hard(tar):
        _file(tar, "local/r1/a.json")
        info = tarfile.TarInfo("local/r1/b.json")
        info.type = tarfile.LNKTYPE
        info.linkname = "local/r1/a.json"
        tar.addfile(info)

    for build in (sym, hard):
        out = tmp_path / build.__name__
        with pytest.raises(ArchiveRejected) as err:
            TarRunArchive(out).unpack(_evil(tmp_path, build), out)
        assert err.value.code == "link"


def test_unpack_rejects_device_and_fifo(tmp_path):
    def fifo(tar):
        info = tarfile.TarInfo("local/r1/pipe")
        info.type = tarfile.FIFOTYPE
        tar.addfile(info)

    out = tmp_path / "out"
    with pytest.raises(ArchiveRejected) as err:
        TarRunArchive(out).unpack(_evil(tmp_path, fifo), out)
    assert err.value.code == "special"


def test_unpack_enforces_size_and_count_caps(tmp_path):
    big = _evil(tmp_path, lambda t: _file(t, "local/r1/big.json", b"0" * 4096))
    out = tmp_path / "o1"
    with pytest.raises(ArchiveRejected) as err:
        TarRunArchive(out, max_bytes=1024).unpack(big, out)
    assert err.value.code == "too_big"
    assert not (out / "local/r1/big.json").exists()

    many = tmp_path / "many.tar.gz"
    with tarfile.open(many, "w:gz") as tar:
        for i in range(5):
            _file(tar, f"local/r1/f{i}.json")
    out = tmp_path / "o2"
    with pytest.raises(ArchiveRejected) as err:
        TarRunArchive(out, max_files=3).unpack(many, out)
    assert err.value.code == "too_many"


def test_unpack_rejects_duplicate_names_and_existing_link_in_target(tmp_path):
    def dup(tar):
        _file(tar, "local/r1/a.json", b"1")
        _file(tar, "local/r1/a.json", b"2")

    out = tmp_path / "o1"
    with pytest.raises(ArchiveRejected):
        TarRunArchive(out).unpack(_evil(tmp_path, dup), out)

    out = tmp_path / "o2"
    out.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (out / "local").symlink_to(outside, target_is_directory=True)
    archive = _evil(tmp_path, lambda t: _file(t, "local/r1/a.json"))
    with pytest.raises(ArchiveRejected):
        TarRunArchive(out).unpack(archive, out)
    assert not any(outside.rglob("*"))


def test_unpack_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a tar")
    out = tmp_path / "out"
    with pytest.raises(ArchiveRejected) as err:
        TarRunArchive(out).unpack(bad, out)
    assert err.value.code == "corrupt"
    assert os.listdir(out) == []
