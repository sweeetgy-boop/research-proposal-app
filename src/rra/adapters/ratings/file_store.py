"""한 줄 평가 저장 — 파일 (ADR 0131).

    <데이터 폴더>/ratings/totals.json   {종류: {shown: 합계, waiting: 합계}}
    <데이터 폴더>/ratings/marks.json    {"asked": [지문…], "closed": [지문…]}

합계 = {counts, hours_count, hours_sum}. 지문을 만드는 비밀은 이 폴더에 두지 않는다(`key_file.py`).

두 파일은 서로 이을 수 없게 둔다: 합계에는 문서·사람·시각이 없고, 표시에는 답이 없다(건너뛴 것과
답한 것이 같은 `closed`). 지문은 **값 순서**로 적어 적힌 순서가 남지 않고, 파일의 고친 시각은
정해진 값으로 맞춰 마지막 답의 시각이 백업 사본에 실리지 않는다
(이 서버의 폴더 시각에는 남는다 — ADR 0131).

폴더 700·파일 600, 같은 폴더의 임시 파일에 쓰고 바꿔치기, 읽고-고쳐-쓰기는 폴더 잠금 안에서.
깨진 파일은 덮어쓰지 않고 `RatingStoreUnavailable` 로 닫는다(관리자가 백업에서 되살린다). 로그는
일어난 일의 갈래만 — 답·지문·종류는 적지 않는다.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, RootModel, ValidationError

from rra.application.ports.rating_store import RatingStoreUnavailable
from rra.domain.models.rating import (
    KEY_PATTERN,
    RatingAnswer,
    RatingBox,
    RatingTotals,
)
from rra.domain.rules import ratings as rules

logger = logging.getLogger("rra.ratings")

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

DIR_MODE = 0o700
FILE_MODE = 0o600
LOCK_NAME = ".lock"
TOTALS_NAME = "totals.json"
MARKS_NAME = "marks.json"
FIXED_TIME = (946684800, 946684800)  # 2000-01-01 — 파일에 답한 시각을 남기지 않는다
_KEY = re.compile(KEY_PATTERN)
_MARK = re.compile(r"[0-9a-f]{64}")


class _Totals(RootModel[dict[str, RatingBox]]):
    pass


class _Marks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asked: set[str] = set()
    closed: set[str] = set()


class FileRatingStore:
    """RatingStorePort — `root` 는 `data/ratings`."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def __repr__(self) -> str:
        return "FileRatingStore()"

    # ── 파일 ─────────────────────────────────────────────
    @contextlib.contextmanager
    def _disk(self, what: str) -> Iterator[None]:
        try:
            yield
        except OSError as exc:
            logger.warning("ratings.store_failed op=%s error=%s", what, type(exc).__name__)
            raise RatingStoreUnavailable(what) from None

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        self.root.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
        os.chmod(self.root, DIR_MODE)
        fd = os.open(self.root / LOCK_NAME, os.O_RDWR | os.O_CREAT, FILE_MODE)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)  # 닫으면 잠금도 풀린다

    def _read(self, name: str, model: Any) -> Any:
        """없으면 빈 값, 꼴이 다르면 닫는다."""
        try:
            body = (self.root / name).read_bytes()
        except FileNotFoundError:
            body = b"{}"
        try:
            return model.model_validate_json(body)
        except ValidationError:
            logger.warning("ratings.store_corrupt file=%s", name)
            raise RatingStoreUnavailable("corrupt") from None

    def _write(self, name: str, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=f".{name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.utime(tmp, FIXED_TIME)
            os.replace(tmp, self.root / name)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise

    def _write_marks(self, marks: _Marks) -> None:
        self._write(MARKS_NAME, {"asked": sorted(marks.asked), "closed": sorted(marks.closed)})

    # ── 포트 ─────────────────────────────────────────────
    def claim(self, mark: str) -> bool:
        if not _MARK.fullmatch(mark):
            raise ValueError("표시의 꼴이 맞지 않습니다.")
        with self._disk("claim"), self._locked():
            marks = self._read(MARKS_NAME, _Marks)
            if mark in marks.asked:
                return False
            marks.asked.add(mark)
            self._write_marks(marks)
            return True

    def close(self, mark: str) -> bool:
        with self._disk("close"), self._locked():
            marks = self._read(MARKS_NAME, _Marks)
            if mark not in marks.asked or mark in marks.closed:
                return False
            marks.closed.add(mark)
            self._write_marks(marks)
            return True

    def add(self, kind: str, answer: RatingAnswer, *, batch: int) -> None:
        if not (_KEY.fullmatch(kind) and _KEY.fullmatch(answer.choice)):
            raise ValueError("합계에 더할 값의 꼴이 맞지 않습니다.")
        with self._disk("add"), self._locked():
            totals = rules.add(self._read(TOTALS_NAME, _Totals).root, kind, answer, batch=batch)
            self._write(TOTALS_NAME, _Totals(totals).model_dump(mode="json"))

    def totals(self) -> RatingTotals:
        with self._disk("read"):
            return self._read(TOTALS_NAME, _Totals).root
