"""알림함 하나 = JSONL 파일 하나 (`inbox.jsonl`). 사용자 알림함과 관리자 알림함이 함께 쓴다.

줄은 표(dict)째로 다룬다 — 이 버전이 모르는 모양의 알림(나중 버전이 더한 종류 등)도 지우지 않고
그대로 둔다. 목록에는 읽을 수 있는 것만 나온다.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from pydantic import ValidationError

from rra.adapters.notify import _files
from rra.domain.models.notification import Notification
from rra.domain.rules import notify as rules

INBOX_FILE = "inbox.jsonl"


def add(folder: Path, notification: Notification, *, keep: int) -> None:
    path = folder / INBOX_FILE
    with _files.locked(folder):
        rows = _files.read_rows(path)
        rows.append(notification.model_dump(mode="json"))
        _files.write_rows(path, rules.trim(rows, keep))


def items(folder: Path) -> list[Notification]:
    out: list[Notification] = []
    for row in _files.read_rows(folder / INBOX_FILE):
        try:
            out.append(Notification.model_validate(row))
        except ValidationError:
            continue
    return out


def mark_read(folder: Path, ids: Collection[str] | None, at: str) -> int:
    path = folder / INBOX_FILE
    if not path.exists():
        return 0
    wanted = None if ids is None else set(ids)
    changed = 0
    with _files.locked(folder):
        rows = _files.read_rows(path)
        for row in rows:
            if row.get("read_at"):
                continue
            if wanted is None or row.get("id") in wanted:
                row["read_at"] = at
                changed += 1
        if changed:
            _files.write_rows(path, rows)
    return changed
