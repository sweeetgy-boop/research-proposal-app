"""올린 자료의 보관함 — 그 문서의 폴더 안 (ADR 0137).

    <문서 폴더>/sources/<자료 id>/original.<확장자> · read.json
    <문서 폴더>/figures/<sha256>
    <문서 폴더>/final_report_job.json · .final_report.lock

문서의 첨부 칸(`files/`)을 쓰지 않는 까닭: 그곳은 파일 스무 개·하나 20MB 까지다. 옛 코드는
이 이름들을 모르고 지나가고, 문서를 지우면 폴더째 지워지고, 백업 묶음에도 폴더째 든다. 권한 700/600.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError

from rra.adapters.runs._fs import ensure_dir, read_json, write_bytes, write_json
from rra.adapters.runs.locks import FileLockClaim, is_locked, try_lock
from rra.application.ports.run_store import RunClaim
from rra.application.ports.source_store import SourceStoreError
from rra.domain.models.final_report_work import ReportJob
from rra.domain.models.source_doc import SourceDoc

logger = logging.getLogger("rra.final_report.store")
SOURCES, FIGURES = "sources", "figures"
JOB_FILE, LOCK_FILE = "final_report_job.json", ".final_report.lock"
_SOURCE = re.compile(r"src\d{1,6}")
_SHA = re.compile(r"[0-9a-f]{64}")
_EXTENSIONS = ("hwpx", "hwp", "pdf", "docx")


def _ext(name: str) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    return ext if ext in _EXTENSIONS else "bin"


def _remove(folder: Path) -> None:
    if folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(folder)


@contextmanager
def _io(what: str) -> Iterator[None]:
    try:
        yield
    except OSError as exc:
        logger.warning("final_report.store_io what=%s error=%s", what, type(exc).__name__)
        raise SourceStoreError(what) from None


class FileSourceStore:
    """folder = (소유자, 문서 번호) → 그 문서의 폴더. 폴더가 없는 저장소(가짜 모드)면 None —
    그때는 메모리에 둔다."""

    def __init__(self, folder: Callable[[str, str], Path | None]):
        self._folder = folder
        self._memory = InMemorySourceStore()

    def put_source(
        self, user: str, doc_id: str, source: str, name: str, data: bytes, doc: SourceDoc
    ) -> None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.put_source(user, doc_id, source, name, data, doc)
        here = self._source_dir(root, source)
        making = here.with_name(f".{source}.making")
        with _io("put"):
            if not root.is_dir():  # 올리는 사이 문서를 지웠다 — 폴더를 되살리지 않는다
                raise SourceStoreError("gone")
            ensure_dir(root / SOURCES)
            for old in (root / SOURCES).glob(".*.making"):  # 앱이 죽어 남은 것
                _remove(old)
            ensure_dir(making)
            try:
                write_bytes(making / f"original.{_ext(name)}", data)
                body = json.dumps(
                    doc.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False
                )
                write_bytes(making / "read.json", body.encode())
                _remove(here)
                making.rename(here)
            except BaseException:
                _remove(making)
                raise
        return None

    def drop_source(self, user: str, doc_id: str, source: str) -> None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.drop_source(user, doc_id, source)
        here = self._source_dir(root, source)
        with _io("drop"):
            _remove(here)
        return None

    def source(self, user: str, doc_id: str, source: str) -> SourceDoc | None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.source(user, doc_id, source)
        try:
            with _io("read"):
                raw = read_json(self._source_dir(root, source) / "read.json")
            return SourceDoc.model_validate(raw)
        except SourceStoreError:
            if (self._source_dir(root, source) / "read.json").exists():
                raise
            return None
        except (ValueError, ValidationError, RecursionError):
            logger.warning("final_report.source_corrupt")
            raise SourceStoreError("corrupt") from None

    def original(self, user: str, doc_id: str, source: str) -> bytes | None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.original(user, doc_id, source)
        here = self._source_dir(root, source)
        for ext in (*_EXTENSIONS, "bin"):
            path = here / f"original.{ext}"
            if path.is_file() and not path.is_symlink():
                with _io("original"):
                    return path.read_bytes()
        return None

    def put_image(self, user: str, doc_id: str, sha: str, data: bytes) -> bool:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.put_image(user, doc_id, sha, data)
        path = self._image_path(root, sha)
        with _io("image"):
            if not root.is_dir():
                raise SourceStoreError("gone")
            ensure_dir(path.parent)
            if path.exists():
                return False
            write_bytes(path, data)
        return True

    def drop_image(self, user: str, doc_id: str, sha: str) -> None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.drop_image(user, doc_id, sha)
        with _io("drop"):
            self._image_path(root, sha).unlink(missing_ok=True)
        return None

    def image(self, user: str, doc_id: str, sha: str) -> bytes | None:
        if not _SHA.fullmatch(sha):
            return None
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.image(user, doc_id, sha)
        path = self._image_path(root, sha)
        if not path.is_file() or path.is_symlink():
            return None
        with _io("image"):
            return path.read_bytes()

    def job(self, user: str, doc_id: str) -> ReportJob | None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.job(user, doc_id)
        try:
            return ReportJob.model_validate(read_json(root / JOB_FILE))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, ValidationError) as exc:
            logger.warning("final_report.job_unreadable error=%s", type(exc).__name__)
            return None

    def save_job(self, user: str, doc_id: str, job: ReportJob) -> None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.save_job(user, doc_id, job)
        with _io("job"):
            write_json(root / JOB_FILE, job.model_dump(mode="json"))
        return None

    def claim(self, user: str, doc_id: str) -> RunClaim | None:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.claim(user, doc_id)
        with _io("lock"):
            fd = try_lock(root / LOCK_FILE)
        return FileLockClaim(fd) if fd is not None else None

    def alive(self, user: str, doc_id: str) -> bool:
        root = self._folder(user, doc_id)
        if root is None:
            return self._memory.alive(user, doc_id)
        with _io("lock"):
            return is_locked(root / LOCK_FILE)

    @staticmethod
    def _source_dir(root: Path, source: str) -> Path:
        if not _SOURCE.fullmatch(source):
            raise SourceStoreError("source id")
        return root / SOURCES / source

    @staticmethod
    def _image_path(root: Path, sha: str) -> Path:
        if not _SHA.fullmatch(sha):
            raise SourceStoreError("image id")
        return root / FIGURES / sha


class _MemoryClaim:
    def __init__(self, held: set[tuple[str, str]], key: tuple[str, str]):
        self._held, self._key = held, key

    def release(self) -> None:
        self._held.discard(self._key)


class InMemorySourceStore:
    def __init__(self) -> None:
        self._sources: dict[tuple[str, str, str], tuple[bytes, str]] = {}
        self._images: dict[tuple[str, str, str], bytes] = {}
        self._jobs: dict[tuple[str, str], str] = {}
        self._held: set[tuple[str, str]] = set()

    def put_source(
        self, user: str, doc_id: str, source: str, name: str, data: bytes, doc: SourceDoc
    ) -> None:
        if not _SOURCE.fullmatch(source):
            raise SourceStoreError("source id")
        self._sources[(user, doc_id, source)] = (data, doc.model_dump_json())

    def drop_source(self, user: str, doc_id: str, source: str) -> None:
        self._sources.pop((user, doc_id, source), None)

    def source(self, user: str, doc_id: str, source: str) -> SourceDoc | None:
        found = self._sources.get((user, doc_id, source))
        return SourceDoc.model_validate_json(found[1]) if found else None

    def original(self, user: str, doc_id: str, source: str) -> bytes | None:
        found = self._sources.get((user, doc_id, source))
        return found[0] if found else None

    def put_image(self, user: str, doc_id: str, sha: str, data: bytes) -> bool:
        if not _SHA.fullmatch(sha):
            raise SourceStoreError("image id")
        new = (user, doc_id, sha) not in self._images
        self._images[(user, doc_id, sha)] = data
        return new

    def drop_image(self, user: str, doc_id: str, sha: str) -> None:
        self._images.pop((user, doc_id, sha), None)

    def image(self, user: str, doc_id: str, sha: str) -> bytes | None:
        return self._images.get((user, doc_id, sha))

    def job(self, user: str, doc_id: str) -> ReportJob | None:
        found = self._jobs.get((user, doc_id))
        return ReportJob.model_validate_json(found) if found else None

    def save_job(self, user: str, doc_id: str, job: ReportJob) -> None:
        self._jobs[(user, doc_id)] = job.model_dump_json()

    def claim(self, user: str, doc_id: str) -> RunClaim | None:
        key = (user, doc_id)
        if key in self._held:
            return None
        self._held.add(key)
        return _MemoryClaim(self._held, key)

    def alive(self, user: str, doc_id: str) -> bool:
        return (user, doc_id) in self._held


def active_locks(runs_root: Path) -> int:
    """지금 쓰고 있는 연구보고서의 수 — 잠금 파일만 본다(`rra runs active`)."""
    return sum(is_locked(p) for p in Path(runs_root).glob(f"*/_docs/*/{LOCK_FILE}"))
