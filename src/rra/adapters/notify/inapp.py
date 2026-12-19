"""앱 안 알림 — 사용자별 알림함과 알림 설정을 파일로 둔다 (ADR 0093).

    <알림 폴더>/<소유자 키>/inbox.jsonl     알림 (종류·한 줄 제목·앱 안 경로·시각·읽은 시각)
    <알림 폴더>/<소유자 키>/prefs.json      알림 설정 (사내 업무메일 주소·받지 않기)

폴더 700·파일 600. 소유자 키는 꼴이 맞을 때만 경로 조각으로 쓴다(`rules.is_user_key` — `..`·`/`·
관리자 알림함 이름은 거절). 주소는 본인이 넣은 것만 있고, 본인의 설정 응답 말고는 어디에도 나가지
않는다.
"""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from pydantic import ValidationError

from rra.adapters.notify import _box, _files
from rra.domain.models.notification import Notification, NotifyPrefs
from rra.domain.rules import notify as rules

PREFS_FILE = "prefs.json"


class FileInbox:
    """InboxPort(사용자 알림함) + PrefsPort."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _folder(self, user: str) -> Path:
        if not rules.is_user_key(user):
            raise ValueError("알림함 이름이 소유자 키가 아닙니다.")
        _files.ensure_dir(self.root)
        return self.root / user

    def add(self, box: str, notification: Notification, *, keep: int) -> None:
        _box.add(self._folder(box), notification, keep=keep)

    def items(self, box: str) -> list[Notification]:
        return _box.items(self._folder(box))

    def mark_read(self, box: str, ids: Collection[str] | None, at: str) -> int:
        return _box.mark_read(self._folder(box), ids, at)

    def load_prefs(self, user: str) -> NotifyPrefs:
        try:
            return NotifyPrefs.model_validate(_files.read_json(self._folder(user) / PREFS_FILE))
        except ValidationError:
            return NotifyPrefs()

    def save_prefs(self, user: str, prefs: NotifyPrefs) -> None:
        folder = self._folder(user)
        with _files.locked(folder):
            _files.write_json(folder / PREFS_FILE, prefs.model_dump(mode="json"))
