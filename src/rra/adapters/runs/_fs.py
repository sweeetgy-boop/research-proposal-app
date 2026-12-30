"""runs/ 파일 쓰기 공통 — 원자적 쓰기, 소유자 전용 권한 (보안 E·I: 디렉터리 700, 파일 600)."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

DIR_MODE = 0o700
FILE_MODE = 0o600


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    os.chmod(path, DIR_MODE)  # umask 영향 제거
    return path


def write_json(path: Path, data: Any) -> None:
    """tmp → fsync → rename. 중간에 죽어도 이전 파일이 온전히 남는다."""
    write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2, default=_default).encode())


def compact(data: Any) -> bytes:
    """들여쓰지 않은 JSON — 큰 문서는 들여쓰는 데 열 배 넘게 걸리고 파일도 커진다."""
    return json.dumps(data, ensure_ascii=False, default=_default).encode("utf-8")


def create_json(path: Path, data: Any) -> bool:
    """그 파일이 **없을 때만** 쓴다 (tmp → fsync → link). 이미 있으면 건드리지 않고 False.
    link 는 대상이 있으면 실패하므로 두 프로세스가 동시에 만들어도 먼저 쓴 쪽만 남는다."""
    body = json.dumps(data, ensure_ascii=False, indent=2, default=_default).encode("utf-8")
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            return False
        return True
    finally:
        tmp.unlink(missing_ok=True)


def write_bytes(path: Path, data: bytes) -> None:
    """tmp → fsync → rename (권한 600)."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, FILE_MODE)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def read_json(path: Path) -> Any:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as f:
        return json.loads(f.read())


def _default(value: Any) -> Any:
    if isinstance(value, set | frozenset):
        return sorted(value)
    raise TypeError(type(value).__name__)
