"""기한 알림을 보낸 기록 — `<데이터 폴더>/deadlines/sent/<날짜>.jsonl` (ADR 0096).

하루에 파일 하나, 줄마다 `{user, project, key}`(소유자 키·과제 id·기한 key — 제목·이름 없음). 폴더
700·파일 600, 원자적 쓰기, 프로세스 사이 잠금(API 와 손으로 돌린 명령이 함께 쓸 때). 기록은 그날의
되풀이를 막는 데만 쓰므로 `keep_days` 보다 오래된 파일은 적을 때 지운다. 백업 대상이 아니다
(잃어도 그날의 알림이 한 번 더 갈 뿐이다).
"""

from __future__ import annotations

import contextlib
import re
from datetime import date, timedelta
from pathlib import Path

from rra.adapters.notify import _files

SENT_DIR = "sent"
KEEP_DAYS = 30
_USER = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_PROJECT = re.compile(r"p-[a-z0-9]{12}")
_KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
_DAY_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})\.jsonl")


def _row(user: str, project_id: str, key: str) -> dict[str, str]:
    """기록 한 줄 — 꼴이 맞지 않는 값은 적지 않는다(경로·기록에 엉뚱한 글자가 들어가지 않게)."""
    if not (_USER.fullmatch(user or "") and _PROJECT.fullmatch(project_id or "")):
        raise ValueError("기한 알림 기록의 받는 사람·과제 꼴이 올바르지 않습니다.")
    if not _KEY.fullmatch(key or ""):
        raise ValueError("기한 알림 기록의 기한 key 꼴이 올바르지 않습니다.")
    return {"user": user, "project": project_id, "key": key}


class FileDeadlineNoticeLog:
    def __init__(self, root: Path, *, keep_days: int = KEEP_DAYS) -> None:
        self.root = Path(root)
        self.keep_days = max(1, int(keep_days))

    @property
    def _folder(self) -> Path:
        return self.root / SENT_DIR

    def _path(self, day: date) -> Path:
        return self._folder / f"{day.isoformat()}.jsonl"

    def sent(self, day: date, user: str, project_id: str, key: str) -> bool:
        wanted = {"user": user, "project": project_id, "key": key}
        return any(row == wanted for row in _files.read_rows(self._path(day)))

    def record(self, day: date, user: str, project_id: str, key: str) -> None:
        row = _row(user, project_id, key)
        path = self._path(day)
        with _files.locked(self._folder):
            rows = _files.read_rows(path)
            if row not in rows:
                rows.append(row)
                _files.write_rows(path, rows)
            self._prune(day)

    def _prune(self, day: date) -> None:
        """오래된 날의 파일을 지운다 — 이름이 날짜 꼴인 것만 본다."""
        oldest = (day - timedelta(days=self.keep_days)).isoformat()
        for path in self._folder.iterdir():
            found = _DAY_FILE.fullmatch(path.name)
            if found and found.group(1) < oldest:
                with contextlib.suppress(OSError):
                    path.unlink()
