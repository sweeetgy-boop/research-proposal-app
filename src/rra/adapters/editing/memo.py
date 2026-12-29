"""자동 저장 기록 — 그 제안서·문서 폴더 안의 새 파일 `editor_working.json` (ADR 0132).

옛 코드는 이 파일을 모르고 지나간다. 폴더와 함께 백업되고 지워진다(권한 600).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from rra.adapters.runs._fs import read_json, write_json
from rra.domain.models.edit_doc import EditMemo

FILE_NAME = "editor_working.json"
logger = logging.getLogger("rra.editor.memo")


class FileEditMemo:
    """folder = (소유자, 번호) → 그 제안서·문서의 폴더. 없는 것이면 예외(저장소의 것 그대로)."""

    def __init__(self, folder: Callable[[str, str], Path]):
        self._folder = folder

    def load(self, owner: str, ref: str) -> EditMemo:
        path = self._folder(owner, ref) / FILE_NAME
        if not path.is_file():
            return EditMemo()
        try:
            return EditMemo.model_validate(read_json(path))
        except (ValueError, OSError, RecursionError) as exc:  # 저장된 버전에는 영향이 없다
            logger.warning("editor.memo_unreadable ref=%s error=%s", ref, type(exc).__name__)
            return EditMemo()

    def save(self, owner: str, ref: str, memo: EditMemo) -> None:
        write_json(
            self._folder(owner, ref) / FILE_NAME, memo.model_dump(mode="json", by_alias=True)
        )


class InMemoryEditMemo:
    def __init__(self) -> None:
        self._memos: dict[tuple[str, str], str] = {}

    def load(self, owner: str, ref: str) -> EditMemo:
        found = self._memos.get((owner, ref))
        return EditMemo.model_validate_json(found) if found else EditMemo()

    def save(self, owner: str, ref: str, memo: EditMemo) -> None:
        self._memos[(owner, ref)] = memo.model_dump_json(by_alias=True)
