"""DisclosureResetPort 구현 — `data/promo/disclosure_reset.json` (ADR 0112).

관리자가 처음 상태로 되돌린 요약문의 기록이다. 켬/끔은 `disclosure_ok.json`, 근거는
`disclosure_evidence.json` 이 정하고(두 파일의 꼴은 바꾸지 않는다 — 되돌리기는 거기서 항목을 지울
뿐이다), 이 파일은 그 옆의 새 파일이다(직전 버전 코드는 읽지 않는다):

    {"version": 1, "items": {"alio:…": "2026-12-24"}}

요약문 doc_id 와 되돌린 날짜만 담긴다(제목·사람·본문 없음). 폴더 700·파일 600, 같은 폴더 임시 파일에
쓰고 바꿔치기, 읽고-고쳐-쓰기는 폴더 잠금(켬 목록·근거 기록과 같은 잠금 파일)으로 한 번에 하나씩.
깨진 파일(JSON 이 아니거나 모양이 다름)은 `disclosure_reset.json.broken-<시각>` 으로 옮기고 — 읽기는
빈 기록, 그때의 쓰기는 거절(`DisclosureStoreBroken`). 빈 기록이면 '되돌린 적 있음' 표시를 잃지만
(다음 채우기가 그 요약문을 고르지 않아도 채울 수 있다) 켜지거나 잠기는 것은 없다.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path

from rra.adapters.promo.disclosure_store import _DAY, _DOC_ID, FILE_MODE, FileDisclosureOk
from rra.application.ports.promo_disclosure import DisclosureStoreBroken

logger = logging.getLogger("rra.promo")

FILE_NAME = "disclosure_reset.json"
MAX_ITEMS = 5000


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


class FileDisclosureReset:
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)
        self.path = self.folder / FILE_NAME
        self.broken = False
        # 켬 목록·근거 기록과 같은 폴더 잠금을 쓴다(같은 `.lock` 파일)
        self._lock = FileDisclosureOk(self.folder)._lock

    def __repr__(self) -> str:
        return "FileDisclosureReset()"

    def _move_broken(self) -> None:
        aside = self.path.with_name(f"{FILE_NAME}.broken-{time.strftime('%Y%m%d%H%M%S')}")
        with contextlib.suppress(OSError):
            os.replace(self.path, aside)
            os.chmod(aside, FILE_MODE)
        self.broken = True
        logger.warning("promo.disclosure_reset_broken moved=true")  # 내용은 남기지 않는다

    def _read(self) -> dict[str, str]:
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
        with self._lock():
            try:
                self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None

    def put(self, changes: Mapping[str, str | None]) -> dict[str, str]:
        """`{doc_id: 날짜 | None(지움)}` 을 한 번의 쓰기로. 날짜는 준 값으로 바꿔 쓴다(다시 되돌린
        날)."""
        if not all(
            isinstance(k, str)
            and _DOC_ID.fullmatch(k)
            and (v is None or (isinstance(v, str) and _DAY.fullmatch(v)))
            for k, v in changes.items()
        ):
            raise ValueError("요약문 번호나 날짜의 모양이 올바르지 않습니다.")
        with self._lock():
            try:
                items = self._read()
            except _Broken:
                self._move_broken()
                raise DisclosureStoreBroken(FILE_NAME) from None
            for doc_id, day in changes.items():
                if day is None:
                    items.pop(doc_id, None)
                else:
                    items[doc_id] = day
            if len(items) > MAX_ITEMS:
                raise ValueError("되돌린 기록이 너무 깁니다.")
            self._write({k: items[k] for k in sorted(items)})
            self.broken = False  # 다시 써졌다 — 안내를 거둔다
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


__all__ = ["FILE_NAME", "FileDisclosureReset"]
