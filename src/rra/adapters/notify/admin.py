"""관리자 알림 — 관리자 알림함과 메일 실패 기록을 파일로 둔다 (ADR 0093).

    <알림 폴더>/admin/inbox.jsonl        관리자 알림 (오류·건의, 안내 …)
    <알림 폴더>/mail_failures.jsonl      메일 실패 기록 (시각·종류·오류 종류 — 주소·본문 없음)

폴더 700·파일 600. 관리자 화면(`/v1/admin/overview`, 관리자 토큰만)이 읽는다.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from pydantic import ValidationError

from rra.adapters.notify import _box, _files
from rra.domain.models.notification import MailFailure, Notification
from rra.domain.rules import notify as rules

FAILURES_FILE = "mail_failures.jsonl"


class FileAdminInbox:
    """InboxPort(관리자 알림함 하나) + MailFailureLogPort."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _folder(self, box: str) -> Path:
        if box != rules.ADMIN_BOX:
            raise ValueError("관리자 알림함이 아닙니다.")
        _files.ensure_dir(self.root)
        return self.root / rules.ADMIN_BOX

    def add(self, box: str, notification: Notification, *, keep: int) -> None:
        _box.add(self._folder(box), notification, keep=keep)

    def items(self, box: str) -> list[Notification]:
        return _box.items(self._folder(box))

    def mark_read(self, box: str, ids: Collection[str] | None, at: str) -> int:
        return _box.mark_read(self._folder(box), ids, at)

    # ── 메일 실패 기록 ─────────────────────────────────────
    def record(self, failure: MailFailure, *, keep: int) -> None:
        path = self.root / FAILURES_FILE
        with _files.locked(self.root):
            rows = _files.read_rows(path)
            rows.append(failure.model_dump(mode="json"))
            _files.write_rows(path, rules.trim(rows, keep))

    def _failures(self) -> list[MailFailure]:
        out: list[MailFailure] = []
        for row in _files.read_rows(self.root / FAILURES_FILE):
            try:
                out.append(MailFailure.model_validate(row))
            except ValidationError:
                continue
        return out

    def recent(self, limit: int = 20) -> list[MailFailure]:
        return list(reversed(self._failures()))[: max(0, limit)]

    def count(self) -> int:
        return len(self._failures())
