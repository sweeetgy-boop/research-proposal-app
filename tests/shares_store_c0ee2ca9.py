"""운영 버전 c0ee2ca9(2026-12-26)의 공유 저장소와 정리(sweep)를 그대로 옮겨 온 것 — 되돌렸을 때 옛 코드가
제안서 공유(ADR 0128)를 건드리지 않는지 본다. 고치지 않는다."""

# ruff: noqa: E501

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from rra.application.ports import DocNotFound, DocUnreadable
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
        return [n[: -len(".json")] for n in names if n.endswith(".json") and is_doc_id(n[:-5])]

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


class OldDesk:
    """`ShareDesk` 의 정리 부분만."""

    def __init__(self, store, projects, settings) -> None:
        self.store = store
        self.projects = projects
        self.settings = settings
        self._monotonic = time.monotonic
        self._last_sweep: float | None = None

    def _gone(self, doc_id: str, owner: str) -> bool:
        """문서가 없어졌는가. 주인 소유자 키를 알면 그 저장소만 본다(문서는 주인을 옮기지 않는다),
        모르면 모든 사용자에서 찾는다. 읽을 수 없는 문서는 있는 것으로 본다(지우지 않는다)."""
        if not owner:
            return self.projects.find_doc_owner(doc_id) is None
        try:
            self.projects.get_doc(owner, doc_id)
        except DocNotFound:
            return True
        except DocUnreadable:
            return False
        return False

    def _comment_owner(self, doc_id: str) -> str:
        try:
            comments = self.store.comments(doc_id)
        except ShareStoreUnreadable:
            return ""
        return next((c.doc_owner for c in comments if c.doc_owner), "")

    def sweep(self, *, force: bool = False) -> int:
        """지워진 문서의 공유·의견을 지운다 — 지운 문서 수. `force` 가 아니면 설정한 간격에 한 번만.
        저장소를 읽지 못하면 아무것도 지우지 않는다."""
        now = self._monotonic()
        interval = self.settings.sweep_interval_seconds
        if not force and self._last_sweep is not None and now - self._last_sweep < interval:
            return 0
        self._last_sweep = now
        try:
            hints: dict[str, str] = {}
            for share in self.store.shares():
                hints.setdefault(share.doc_id, share.owner)
            doc_ids = set(hints) | set(self.store.comment_doc_ids())
        except ShareStoreUnreadable:
            return 0
        dropped = 0
        for doc_id in sorted(doc_ids):
            if not self._gone(doc_id, hints.get(doc_id) or self._comment_owner(doc_id)):
                continue
            try:
                self.store.drop_doc(doc_id)
            except ShareStoreUnreadable:
                continue
            dropped += 1
        if dropped:
            logger.info("shares.swept count=%d", dropped)
        return dropped
