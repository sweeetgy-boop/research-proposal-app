"""알림 파일 저장의 공용 도우미 — 폴더 700·파일 600, 원자적 쓰기, 프로세스 사이 잠금.

파일에는 알림(종류·한 줄 제목·앱 안 경로·시각)과 알림 설정만 담긴다. 잠금은 API 프로세스와
손으로 돌린 명령(`rra notify run-daily`)이 같은 알림함을 함께 고칠 때를 위한 것이다.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"


def ensure_dir(path: Path) -> Path:
    """폴더를 만들고 권한을 700 으로 맞춘다(이미 있어도)."""
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


@contextlib.contextmanager
def locked(folder: Path) -> Iterator[None]:
    """그 폴더의 읽고-고쳐-쓰기를 한 번에 하나씩만."""
    ensure_dir(folder)
    fd = os.open(folder / LOCK_NAME, os.O_RDWR | os.O_CREAT, FILE_MODE)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def write_atomic(path: Path, text: str) -> None:
    """같은 폴더의 임시 파일에 쓰고 바꿔치기 — 쓰다 멈춰도 옛 파일이 남는다. 파일 600."""
    ensure_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, FILE_MODE)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def read_rows(path: Path) -> list[dict[str, Any]]:
    """JSONL → 줄마다 표(dict). 파일이 없으면 빈 목록, 표가 아닌 줄·깨진 줄은 건너뛴다."""
    try:
        text = path.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return []
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows]
    write_atomic(path, "".join(f"{line}\n" for line in lines))


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def write_json(path: Path, value: dict[str, Any]) -> None:
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
