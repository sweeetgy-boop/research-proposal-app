"""DisclosureOkPort 구현 — `data/promo/disclosure_ok.json` (ADR 0106 덧붙임).

파일에는 요약문 doc_id 와 켠 날짜만 담긴다(제목·사람·본문 없음):
    {"version": 1, "items": {"alio:…": "2026-12-21"}}
폴더 700·파일 600, 같은 폴더 임시 파일에 쓰고 바꿔치기(쓰다 멈춰도 옛 파일이 남는다),
읽고-고쳐-쓰기는
폴더 잠금으로 한 번에 하나씩. 깨진 파일(JSON 이 아니거나 모양이 다름)은
`disclosure_ok.json.broken-<시각>`
으로 옮기고 — 읽기는 빈 목록(기본 제외), 그때의 쓰기는 거절(`DisclosureStoreBroken`).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
import time
from collections.abc import Iterator, Mapping
from pathlib import Path

from rra.application.ports.promo_disclosure import DisclosureStoreBroken

try:  # POSIX 만 — 없으면 잠금 없이 돈다(원자적 쓰기는 그대로)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

logger = logging.getLogger("rra.promo")

DIR_MODE = 0o700
FILE_MODE = 0o600
FILE_NAME = "disclosure_ok.json"
MAX_ITEMS = 5000
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_DOC_ID = re.compile(r"[A-Za-z0-9_\-]{1,40}:[^\s/\\]{1,160}")


class _Broken(ValueError):
    pass


def _parse(text: str) -> dict[str, str]:
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        raise _Broken("모양")
    out: dict[str, str] = {}
    for key, day in data["items"].items():
        if not (isinstance(key, str) and _DOC_ID.fullmatch(key)):
            raise _Broken("번호")
        if not (isinstance(day, str) and _DAY.fullmatch(day)):
            raise _Broken("날짜")
        out[key] = day
    return out


class FileDisclosureOk:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)
        self.path = self.folder / FILE_NAME
        self.broken = False

    def __repr__(self) -> str:
        return "FileDisclosureOk()"

    def _ensure(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(self.folder, DIR_MODE)

    @contextlib.contextmanager
    def _lock(self) -> Iterator[None]:
        self._ensure()
        fd = os.open(self.folder / ".lock", os.O_RDWR | os.O_CREAT, FILE_MODE)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _move_broken(self) -> None:
        aside = self.path.with_name(f"{FILE_NAME}.broken-{time.strftime('%Y%m%d%H%M%S')}")
        with contextlib.suppress(OSError):
            os.replace(self.path, aside)
            os.chmod(aside, FILE_MODE)
        self.broken = True
        logger.warning("promo.disclosure_ok_broken moved=true")  # 내용은 남기지 않는다

    def _read(self) -> dict[str, str]:
        """(잠금 안에서) 파일 → 목록. 깨졌으면 _Broken."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except (FileNotFoundError, NotADirectoryError):
            return {}
        try:
            return _parse(text)
        except (ValueError, TypeError) as exc:
            raise _Broken(str(exc)) from None

    def load(self) -> dict[str, str]:
        with self._lock():
            try:
                return self._read()
            except _Broken:
                self._move_broken()
                return {}

    def check(self) -> None:
        """쓰기 전에 읽어 본다 — 깨졌으면 옮기고 거절(읽기가 먼저 조용히 옮겨 버리지 않게)."""
        with self._lock():
            try:
                self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None

    def set(self, doc_id: str, on: bool, day: str) -> dict[str, str]:
        return self.set_many({doc_id: on}, day)

    def set_many(self, changes: Mapping[str, bool], day: str) -> dict[str, str]:
        """여러 건을 한 번의 쓰기로 — 켜는 것은 처음 켠 날을 지킨다. 바뀐 것이 없어도 깨진 파일이면
        옮기고 거절한다(`set` 과 같다)."""
        if not _DAY.fullmatch(day or "") or not all(
            isinstance(k, str) and _DOC_ID.fullmatch(k) for k in changes
        ):
            raise ValueError("요약문 번호나 날짜의 모양이 올바르지 않습니다.")
        with self._lock():
            try:
                items = self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None
            for doc_id, on in changes.items():
                if on:
                    items.setdefault(doc_id, day)
                else:
                    items.pop(doc_id, None)
            if len(items) > MAX_ITEMS:
                raise ValueError("공개 확인 목록이 너무 깁니다.")
            self._write({k: items[k] for k in sorted(items)})
            return items

    def _write(self, items: dict[str, str]) -> None:
        text = json.dumps({"version": 1, "items": items}, ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix=f".{FILE_NAME}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp, FILE_MODE)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
