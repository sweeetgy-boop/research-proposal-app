"""공유와 의견 저장 — 파일 (ADR 0103).

    <데이터 폴더>/shares/shares.json              공유 목록 {"shares": [...]}
    <데이터 폴더>/shares/comments/<문서 id>.json   그 문서의 의견 {"comments": [...]}

폴더 700·파일 600, 같은 폴더의 임시 파일에 쓰고 바꿔치기(쓰다 멈춰도 옛 파일이 남는다),
읽고-고쳐-쓰기는
폴더 잠금(flock) 안에서 한다. 사번 원문은 없다(받는 사람·쓴 사람은 소유자 키). 이 버전이 읽지 못하는
줄은 목록에서만 빠지고 다음에 쓸 때도 그대로 남는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rra.domain.models.shares import Share, ShareComment
from rra.domain.rules.project_ids import is_doc_id

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
SHARES_FILE = "shares.json"
COMMENTS_DIR = "comments"


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


class FileShareStore:
    """ShareStorePort — `root` 는 기능 전용 폴더(`data/shares`)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    # ── 파일 ───────────────────────────────────────────────
    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        _ensure_dir(self.root)
        fd = os.open(self.root / LOCK_NAME, os.O_RDWR | os.O_CREAT, FILE_MODE)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    @staticmethod
    def _read(path: Path, key: str) -> list[dict[str, Any]]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, NotADirectoryError, ValueError):
            return []
        rows = data.get(key) if isinstance(data, dict) else None
        return [row for row in rows or [] if isinstance(row, dict)]

    @staticmethod
    def _write(path: Path, key: str, rows: list[dict[str, Any]]) -> None:
        folder = _ensure_dir(path.parent)
        body = json.dumps({key: rows}, ensure_ascii=False, separators=(",", ":"))
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{path.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    @staticmethod
    def _parse(model: type[BaseModel], row: dict[str, Any]) -> Any:
        try:
            return model.model_validate(row)
        except ValidationError:
            return None

    @property
    def _shares_path(self) -> Path:
        return self.root / SHARES_FILE

    def _comments_path(self, doc_id: str) -> Path | None:
        if not is_doc_id(doc_id):
            return None
        return self.root / COMMENTS_DIR / f"{doc_id}.json"

    @staticmethod
    def _upsert(rows: list[dict[str, Any]], item: BaseModel) -> list[dict[str, Any]]:
        dumped = item.model_dump(mode="json")
        ident = dumped["id"]
        for index, row in enumerate(rows):
            if row.get("id") == ident:
                rows[index] = dumped
                return rows
        rows.append(dumped)
        return rows

    # ── 공유 ───────────────────────────────────────────────
    def shares(self) -> list[Share]:
        found = (self._parse(Share, row) for row in self._read(self._shares_path, "shares"))
        return [s for s in found if s is not None]

    def save_share(self, share: Share) -> None:
        with self._locked():
            rows = self._read(self._shares_path, "shares")
            self._write(self._shares_path, "shares", self._upsert(rows, share))

    def delete_share(self, share_id: str) -> bool:
        with self._locked():
            rows = self._read(self._shares_path, "shares")
            kept = [row for row in rows if row.get("id") != share_id]
            if len(kept) == len(rows):
                return False
            self._write(self._shares_path, "shares", kept)
            return True

    # ── 의견 ───────────────────────────────────────────────
    def comments(self, doc_id: str) -> list[ShareComment]:
        path = self._comments_path(doc_id)
        if path is None:
            return []
        found = (self._parse(ShareComment, row) for row in self._read(path, "comments"))
        return [c for c in found if c is not None and c.doc_id == doc_id]

    def save_comment(self, comment: ShareComment) -> None:
        path = self._comments_path(comment.doc_id)
        if path is None:
            raise ValueError("문서 번호의 꼴이 맞지 않습니다.")
        with self._locked():
            rows = self._read(path, "comments")
            self._write(path, "comments", self._upsert(rows, comment))

    def delete_comment(self, doc_id: str, comment_id: str) -> bool:
        path = self._comments_path(doc_id)
        if path is None:
            return False
        with self._locked():
            rows = self._read(path, "comments")
            kept = [row for row in rows if row.get("id") != comment_id]
            if len(kept) == len(rows):
                return False
            self._write(path, "comments", kept)
            return True

    def drop_doc(self, doc_id: str) -> None:
        with self._locked():
            rows = self._read(self._shares_path, "shares")
            kept = [row for row in rows if row.get("doc_id") != doc_id]
            if len(kept) != len(rows):
                self._write(self._shares_path, "shares", kept)
            path = self._comments_path(doc_id)
            if path is not None:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
