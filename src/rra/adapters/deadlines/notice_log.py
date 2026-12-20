"""기한 알림을 보낸 기록 — `<데이터 폴더>/deadlines/sent/<날짜>.jsonl` (ADR 0096).

하루에 파일 하나, 줄마다 `{user, project, key}`(소유자 키·과제 id·기한 key — 제목·이름 없음). 폴더
700·파일 600, 원자적 쓰기(같은 폴더 임시 파일 → 바꿔치기), 프로세스 사이 잠금(API 와 손으로 돌린
명령이 함께 쓸 때). 기록은 그날의 되풀이를 막는 데만 쓰므로 `keep_days` 보다 오래된 파일은 적을 때
지운다. `rra db backup` 묶음 `<사본>.deadlines.tar.gz` 에 든다(ADR 0102).

**깨진 파일**(UTF-8 이 아닌 바이트·잘린 줄·꼴이 다른 줄)은 읽을 수 있는 줄만 살린다 — 읽기가 예외를
내면 하루 일이 "보낸 적 없음"으로 보고 `--force` 마다 같은 알림을 또 보낸다. 다음에 적을 때
살린 줄만 다시 써서 파일이 스스로 고쳐진다. 다른 기능의 파일 도우미에 기대지 않는다
(표준 라이브러리만).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

SENT_DIR = "sent"
KEEP_DAYS = 30
DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
_USER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_PROJECT = re.compile(r"p-[a-z0-9]{12}")
_KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
_DAY_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})\.jsonl")
_FIELDS = ("user", "project", "key")


def _row(user: str, project_id: str, key: str) -> dict[str, str]:
    """기록 한 줄 — 꼴이 맞지 않는 값은 적지 않는다(경로·기록에 엉뚱한 글자가 들어가지 않게)."""
    if not all(isinstance(v, str) for v in (user, project_id, key)):
        raise ValueError("기한 알림 기록의 값은 글자입니다.")
    if not (_USER.fullmatch(user) and _PROJECT.fullmatch(project_id)):
        raise ValueError("기한 알림 기록의 받는 사람·과제 꼴이 올바르지 않습니다.")
    if not _KEY.fullmatch(key):
        raise ValueError("기한 알림 기록의 기한 key 꼴이 올바르지 않습니다.")
    return {"user": user, "project": project_id, "key": key}


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


@contextlib.contextmanager
def _locked(folder: Path) -> Iterator[None]:
    """그 폴더의 읽고-고쳐-쓰기를 한 번에 하나씩만."""
    _ensure_dir(folder)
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


def read_rows(path: Path) -> tuple[list[dict[str, str]], bool]:
    """(읽을 수 있는 기록 줄, 깨진 줄이 있었나). 파일이 없으면 ([], False). 줄마다 따로 디코딩해
    UTF-8 이 아닌 바이트·잘린 JSON·꼴이 다른 줄은 그 줄만 버린다."""
    try:
        data = path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return [], False
    rows: list[dict[str, str]] = []
    damaged = bool(data) and not data.endswith(b"\n")  # 마지막 줄이 잘렸다
    for raw in data.split(b"\n"):
        if not raw.strip():
            continue
        try:
            value = json.loads(raw.decode("utf-8"))
            rows.append(_row(*(value[name] for name in _FIELDS)))
        except (UnicodeDecodeError, ValueError, TypeError, KeyError):
            damaged = True
    return rows, damaged


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    """같은 폴더의 임시 파일에 쓰고 바꿔치기 — 쓰다 멈춰도 옛 파일이 남는다. 파일 600."""
    _ensure_dir(path.parent)
    text = "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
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


class FileDeadlineNoticeLog:
    def __init__(self, root: Path, *, keep_days: int = KEEP_DAYS) -> None:
        self.root = Path(root)
        self.keep_days = max(1, int(keep_days))

    @property
    def _folder(self) -> Path:
        return self.root / SENT_DIR

    def _path(self, day: date) -> Path:
        return self._folder / f"{day.isoformat()}.jsonl"

    def sent(self, day: date, user: str, project_id: str, key: str) -> bool:
        wanted = {"user": user, "project": project_id, "key": key}
        rows, _damaged = read_rows(self._path(day))
        return wanted in rows

    def record(self, day: date, user: str, project_id: str, key: str) -> None:
        row = _row(user, project_id, key)
        path = self._path(day)
        with _locked(self._folder):
            rows, damaged = read_rows(path)
            if row not in rows:
                rows.append(row)
                damaged = True
            if damaged:  # 새 줄이 있거나 깨진 줄을 버렸다 — 살린 줄로 다시 쓴다
                write_rows(path, rows)
            self._prune(day)

    def _prune(self, day: date) -> None:
        """오래된 날의 파일을 지운다 — 이름이 날짜 꼴인 것만 본다."""
        oldest = (day - timedelta(days=self.keep_days)).isoformat()
        for path in self._folder.iterdir():
            found = _DAY_FILE.fullmatch(path.name)
            if found and found.group(1) < oldest:
                with contextlib.suppress(OSError):
                    path.unlink()
