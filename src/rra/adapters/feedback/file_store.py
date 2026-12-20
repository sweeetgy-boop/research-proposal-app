"""오류·건의 접수 기록 — 파일 하나(JSONL)에 최근 건만 남긴다 (ADR 0098).

    <데이터 폴더>/feedback/reports/reports.jsonl

`data/feedback/` 에는 다른 기록(선택 기록·카드 수정 짝 `*.jsonl`)이 이미 있다 — 섞이지 않게 하위
폴더 `reports/` 만 쓰고 그 밖의 파일은 건드리지 않는다. 폴더 700·파일 600, 같은 폴더의 임시 파일에
쓰고 바꿔치기(쓰다 멈춰도 옛 파일이 남는다), 읽고-고쳐-쓰기는 폴더 잠금(flock) 안에서 한다.
줄마다 접수 한 건(`FeedbackReport` — 내용·화면 이름·가린 경로·계정 종류·시각·앱 버전·상태·
소유자 키).
이 버전이 읽지 못하는 줄은 목록에서만 빠지고 지워지지 않는다.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from rra.domain.models.feedback import FeedbackReport, FeedbackStatus
from rra.domain.rules import feedback as rules

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
REPORTS_FILE = "reports.jsonl"


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(path, DIR_MODE)
    return path


class FileFeedbackStore:
    """FeedbackStorePort — `root` 는 접수 기록 전용 폴더(`data/feedback/reports`)."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    @property
    def path(self) -> Path:
        return self.root / REPORTS_FILE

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

    def _read(self) -> list[dict[str, Any]]:
        try:
            text = self.path.read_text(encoding="utf-8")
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

    def _write(self, rows: list[dict[str, Any]]) -> None:
        _ensure_dir(self.root)
        body = "".join(
            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows
        )
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=f".{REPORTS_FILE}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    @staticmethod
    def _parse(row: dict[str, Any]) -> FeedbackReport | None:
        try:
            return FeedbackReport.model_validate(row)
        except ValidationError:
            return None

    # ── 포트 ───────────────────────────────────────────────
    def add(self, report: FeedbackReport, *, keep: int) -> None:
        with self._locked():
            rows = self._read()
            rows.append(report.model_dump(mode="json"))
            self._write(rules.trim(rows, keep))

    def items(self) -> list[FeedbackReport]:
        out: list[FeedbackReport] = []
        for row in self._read():
            report = self._parse(row)
            if report is not None:
                out.append(report)
        return out

    def set_status(self, feedback_id: str, status: FeedbackStatus) -> FeedbackReport | None:
        if not rules.is_feedback_id(feedback_id):
            return None
        with self._locked():
            rows = self._read()
            for index, row in enumerate(rows):
                if row.get("id") != feedback_id:
                    continue
                report = self._parse(row)
                if report is None:
                    return None
                changed = report.model_copy(update={"status": status})
                rows[index] = changed.model_dump(mode="json")
                self._write(rows)
                return changed
        return None

    def times_of(self, key: str) -> list[str]:
        return [
            row["created_at"]
            for row in self._read()
            if (row.get("intake") or row.get("owner")) == key
            and isinstance(row.get("created_at"), str)
        ]

    def guest_times(self) -> list[str]:
        return [
            row["created_at"]
            for row in self._read()
            if row.get("account_kind") == "guest" and isinstance(row.get("created_at"), str)
        ]
