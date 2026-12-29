"""공유와 의견 저장 — 파일 (ADR 0103).

    <데이터 폴더>/shares/shares.json              공유 목록 {"shares": [...]}
    <데이터 폴더>/shares/comments/<문서 id>.json   그 문서의 의견 {"comments": [...]}

제안서 공유(ADR 0128)는 같은 꼴의 파일을 `shares/proposals/` 에 따로 둔다 — 앞선 버전의 정리가
모르는 번호의 공유를 지우지 못하게.

폴더 700·파일 600, 같은 폴더의 임시 파일에 쓰고 바꿔치기(쓰다 멈춰도 옛 파일이 남는다),
읽고-고쳐-쓰기는 폴더 잠금(flock) 안에서 한다. 사번 원문은 없다(받는 사람·쓴 사람은 소유자 키). 이
버전이 읽지 못하는 줄은 목록에서만 빠지고 다음에 쓸 때도 그대로 남는다.

파일 전체가 깨졌으면(JSON 이 아니거나 모양이 다르면) 빈 목록으로 읽지 않는다 — 그러면 다음 저장이
기존 공유를 덮어쓴다. 깨진 파일은 옆에 `<이름>.corrupt-<시각>` 으로 옮겨 두고
`ShareStoreUnreadable` 을 낸다. 그 옮긴 파일이 남아 있는 동안 그 파일(공유 목록 또는 그 문서의
의견)의 읽기·쓰기는 계속 이 예외로 닫힌다 — 관리자가 살펴보고 치운다. 다른 디스크 오류(`OSError`)도
같은 예외다. 로그는 일어난 일과 갈래만.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rra.application.ports.share_store import STORE_UNREADABLE, ShareStoreUnreadable
from rra.domain.models.shares import Share, ShareComment
from rra.domain.rules.project_ids import is_doc_id

logger = logging.getLogger("rra.shares")

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
SHARES_FILE = "shares.json"
COMMENTS_DIR = "comments"
CORRUPT_TAG = ".corrupt-"


def _kind(path: Path) -> str:
    return "shares" if path.name == SHARES_FILE else "comments"


@contextlib.contextmanager
def _disk(what: str) -> Iterator[None]:
    """디스크 오류(OSError)를 저장소 예외로 — 500 대신 닫힌 안내. 로그에는 갈래와 오류 종류만."""
    try:
        yield
    except ShareStoreUnreadable:
        raise
    except OSError as exc:
        logger.warning("shares.store_failed op=%s error=%s", what, type(exc).__name__)
        raise ShareStoreUnreadable(STORE_UNREADABLE) from None


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


class FileShareStore:
    """ShareStorePort — `root` 는 기능 전용 폴더(`data/shares`)."""

    def __init__(self, root: Path, *, is_id: Callable[[object], bool] = is_doc_id) -> None:
        self.root = Path(root)
        self._is_id = is_id  # 파일 이름에 쓰는 문서 번호의 꼴 (제안서 공유는 제안서 번호)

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
    def _quarantined(path: Path) -> bool:
        """깨져서 옆으로 옮긴 파일이 남아 있는가 — 있으면 그 파일은 닫혀 있다."""
        return any(path.parent.glob(f"{path.name}{CORRUPT_TAG}*"))

    @staticmethod
    def _quarantine(path: Path) -> ShareStoreUnreadable:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        with contextlib.suppress(OSError):
            os.replace(path, path.with_name(f"{path.name}{CORRUPT_TAG}{stamp}"))
        logger.warning("shares.store_corrupt kind=%s", _kind(path))
        return ShareStoreUnreadable(STORE_UNREADABLE)

    def _read(self, path: Path, key: str) -> list[dict[str, Any]]:
        if self._quarantined(path):
            raise ShareStoreUnreadable(STORE_UNREADABLE)
        try:
            text = path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return []
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        rows = data.get(key) if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise self._quarantine(path)
        return [row for row in rows if isinstance(row, dict)]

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
        if not self._is_id(doc_id):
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
        with _disk("read"):
            rows = self._read(self._shares_path, "shares")
        found = (self._parse(Share, row) for row in rows)
        return [s for s in found if s is not None]

    def save_share(self, share: Share) -> None:
        with _disk("write"), self._locked():
            rows = self._read(self._shares_path, "shares")
            self._write(self._shares_path, "shares", self._upsert(rows, share))

    def delete_share(self, share_id: str) -> bool:
        with _disk("write"), self._locked():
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
        with _disk("read"):
            rows = self._read(path, "comments")
        found = (self._parse(ShareComment, row) for row in rows)
        return [c for c in found if c is not None and c.doc_id == doc_id]

    def save_comment(self, comment: ShareComment) -> None:
        path = self._comments_path(comment.doc_id)
        if path is None:
            raise ValueError("문서 번호의 꼴이 맞지 않습니다.")
        with _disk("write"), self._locked():
            rows = self._read(path, "comments")
            self._write(path, "comments", self._upsert(rows, comment))

    def delete_comment(self, doc_id: str, comment_id: str) -> bool:
        path = self._comments_path(doc_id)
        if path is None:
            return False
        with _disk("write"), self._locked():
            rows = self._read(path, "comments")
            kept = [row for row in rows if row.get("id") != comment_id]
            if len(kept) == len(rows):
                return False
            self._write(path, "comments", kept)
            return True

    def comment_doc_ids(self) -> list[str]:
        folder = self.root / COMMENTS_DIR
        with _disk("read"):
            if not folder.is_dir():
                return []
            names = sorted(p.name for p in folder.iterdir())
        return [n[: -len(".json")] for n in names if n.endswith(".json") and self._is_id(n[:-5])]

    def drop_doc(self, doc_id: str) -> None:
        with _disk("write"), self._locked():
            rows = self._read(self._shares_path, "shares")
            kept = [row for row in rows if row.get("doc_id") != doc_id]
            if len(kept) != len(rows):
                self._write(self._shares_path, "shares", kept)
            path = self._comments_path(doc_id)
            if path is not None:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
