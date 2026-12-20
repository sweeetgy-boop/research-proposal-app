"""RunArchivePort 구현 — run 폴더를 tar.gz 한 파일로 묶고 안전하게 푼다 (ADR 0087).

묶기: os.walk(followlinks=False) — 링크(파일·폴더)는 따라가지 않고 건너뛴다, 락·임시 파일 제외.
파일은 메모리로 읽은 뒤 넣는다(백업 중 run 이 파일을 바꿔도 머리글 크기와 본문이 어긋나지 않게).
묶음 안 권한은 폴더 700·파일 600, 소유자 정보는 지운다. 쓰는 중에는 숨은 임시 이름 → 끝나면 rename.

풀기(보안 B): 묶음 안 이름은 `domain/rules/backup_archive.safe_relpath` 를 지나야 하고,
일반 파일·폴더 말고는(링크·하드링크·장치) 거절한다. 전체 바이트·항목 수 상한, 같은 이름 두 번 거절,
대상 폴더 밖으로 나가면 거절. tarfile.extract 를 쓰지 않고 직접 쓴다(O_EXCL|O_NOFOLLOW, 600).
"""

from __future__ import annotations

import io
import os
import secrets
import tarfile
from pathlib import Path

from rra.application.ports.maintenance import ArchiveRejected
from rra.domain.rules.backup_archive import is_scratch, safe_relpath

DIR_MODE = 0o700
FILE_MODE = 0o600
_CHUNK = 1 << 20


class TarRunArchive:
    def __init__(self, root: Path, *, max_bytes: int = 4 << 30, max_files: int = 200_000):
        self.root = Path(root)
        self.max_bytes = int(max_bytes)
        self.max_files = int(max_files)

    # ── 묶기 ──────────────────────────────────────────────
    def pack(self, dest: Path) -> dict[str, int]:
        dest = Path(dest)
        if dest.exists():
            raise FileExistsError("archive exists")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.{secrets.token_hex(4)}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
        counts = {"runs": 0, "files": 0, "bytes": 0, "skipped": 0}
        try:
            with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
                if self.root.is_dir() and not self.root.is_symlink():
                    self._pack_tree(tar, counts)
            os.replace(tmp, dest)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        os.chmod(dest, FILE_MODE)
        return counts

    def _pack_tree(self, tar: tarfile.TarFile, counts: dict[str, int]) -> None:
        for top, dirs, files in os.walk(self.root, followlinks=False):
            here = Path(top)
            rel_dir = here.relative_to(self.root)
            kept = []
            for name in sorted(dirs):
                if (here / name).is_symlink():
                    counts["skipped"] += 1
                    continue
                kept.append(name)
                rel = (rel_dir / name).as_posix()
                tar.addfile(_info(rel, tarfile.DIRTYPE, DIR_MODE))
                # runs/<소유자>/<run> — `_projects`·`_docs`(과제 폴더, ADR 0092)는 묶음에 넣되
                # run 으로 세지 않는다
                if len(rel_dir.parts) == 1 and not name.startswith("_"):
                    counts["runs"] += 1
            dirs[:] = kept
            for name in sorted(files):
                path = here / name
                if is_scratch(name) or path.is_symlink() or not path.is_file():
                    counts["skipped"] += 1
                    continue
                try:
                    data = _read_nofollow(path)
                except (FileNotFoundError, IsADirectoryError, OSError):
                    counts["skipped"] += 1  # 백업 중 지워졌거나 바뀌었다
                    continue
                info = _info((rel_dir / name).as_posix(), tarfile.REGTYPE, FILE_MODE)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                counts["files"] += 1
                counts["bytes"] += len(data)

    # ── 풀기 ──────────────────────────────────────────────
    def unpack(self, archive: Path, dest: Path) -> dict[str, int]:
        dest = Path(dest)
        # 없는 윗폴더도 700 으로 (기능 묶음은 data/feedback/reports 처럼 한 단계 더 깊다, ADR 0102)
        for folder in [*reversed([p for p in dest.parents if not p.exists()]), dest]:
            folder.mkdir(mode=DIR_MODE, exist_ok=True)
        os.chmod(dest, DIR_MODE)
        base = dest.resolve()
        counts = {"runs": 0, "files": 0, "bytes": 0}
        seen: set[str] = set()
        entries = 0
        try:
            with tarfile.open(archive, mode="r:gz") as tar:
                for member in tar:
                    entries += 1
                    if entries > self.max_files:
                        raise ArchiveRejected("too_many")
                    name = member.name.rstrip("/") if member.isdir() else member.name
                    if not safe_relpath(name) or name in seen:
                        raise ArchiveRejected("unsafe_path")
                    seen.add(name)
                    if member.issym() or member.islnk():
                        raise ArchiveRejected("link")
                    target = base / name
                    if not target.resolve().is_relative_to(base):
                        raise ArchiveRejected("unsafe_path")
                    if member.isdir():
                        _make_dirs(base, target)
                        parts = Path(name).parts
                        if len(parts) == 2 and not parts[1].startswith("_"):
                            counts["runs"] += 1
                        continue
                    if not member.isreg():
                        raise ArchiveRejected("special")
                    if counts["bytes"] + member.size > self.max_bytes:
                        raise ArchiveRejected("too_big")
                    _make_dirs(base, target.parent)
                    counts["bytes"] += _write_member(tar, member, target)
                    counts["files"] += 1
        except (tarfile.TarError, EOFError, OSError) as exc:
            if isinstance(exc, FileExistsError):
                raise ArchiveRejected("unsafe_path") from None
            raise ArchiveRejected("corrupt") from None
        return counts


def _info(name: str, kind: bytes, mode: int) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.mode = mode
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _read_nofollow(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        return f.read()


def _make_dirs(base: Path, folder: Path) -> None:
    """base 아래 폴더를 하나씩 만든다 (700). 중간에 링크가 있으면 거절."""
    current = base
    for part in folder.relative_to(base).parts:
        current = current / part
        if current.is_symlink():
            raise ArchiveRejected("link")
        if not current.exists():
            current.mkdir(mode=DIR_MODE)
            os.chmod(current, DIR_MODE)
        elif not current.is_dir():
            raise ArchiveRejected("unsafe_path")


def _write_member(tar: tarfile.TarFile, member: tarfile.TarInfo, target: Path) -> int:
    src = tar.extractfile(member)
    if src is None:
        raise ArchiveRejected("special")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
    written = 0
    with os.fdopen(fd, "wb") as out, src:
        while chunk := src.read(_CHUNK):
            written += len(chunk)
            if written > member.size:
                raise ArchiveRejected("corrupt")
            out.write(chunk)
    return written
