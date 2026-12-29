"""자동 저장 기록 — 그 제안서·문서 폴더 안의 새 파일 `editor_working.json` (ADR 0132).

옛 코드는 이 파일을 모르고 지나간다. 폴더와 함께 백업되고 지워진다(권한 600).

- 읽지 못한 것(디스크 오류)과 깨진 것을 가른다. 앞의 것은 `EditUnavailable` 로 올린다 — 빈 기록으로
  보면 쓰던 글을 덮고 번호가 처음으로 돌아간다.
- 깨진 파일은 `<이름>.corrupt-<시각>` 으로 남기고, 읽을 수 있는 칸은 살려 새 파일을 바로 쓴다.
  번호를 모르면 지금 시각(밀리초)에서 시작한다 — 화면들이 쥔 옛 번호와 겹치면 남의 글을 덮는다.
- 더 새 코드가 더한 칸은 떼고 읽는다(깨진 것이 아니다).
"""

from __future__ import annotations

import copy
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from rra.adapters.runs._fs import read_json, write_json
from rra.application.ports.editable_doc import EditUnavailable
from rra.domain.models.edit_doc import EditMemo

FILE_NAME = "editor_working.json"
CORRUPT_TAG = ".corrupt-"
_PIECES = ("cells", "leftover")  # 하나가 깨져도 나머지는 살리는 칸
logger = logging.getLogger("rra.editor.memo")


class FileEditMemo:
    """folder = (소유자, 번호) → 그 제안서·문서의 폴더. 없는 것이면 예외(저장소의 것 그대로).
    폴더가 없는 저장소(가짜 모드)면 None — 그때는 메모리에 둔다."""

    def __init__(
        self,
        folder: Callable[[str, str], Path | None],
        *,
        stamp: Callable[[], int] = lambda: time.time_ns() // 1_000_000,
    ):
        self._folder, self._stamp = folder, stamp
        self._memory = InMemoryEditMemo()

    def load(self, owner: str, ref: str) -> EditMemo:
        folder = self._folder(owner, ref)
        if folder is None:
            return self._memory.load(owner, ref)
        path = folder / FILE_NAME
        try:
            raw = read_json(path)
        except FileNotFoundError:
            return EditMemo()
        except (ValueError, RecursionError):
            raw = None
        except OSError as exc:
            raise self._unavailable(ref, exc) from None
        memo, whole = _readable(raw)
        if whole and memo is not None:
            return memo
        stamp = self._stamp()
        kept = memo or EditMemo()
        kept = kept.model_copy(
            update={
                "rev": max(stamp, kept.rev + 1),
                "broken": True,
                "screen": "",  # 열려 있던 화면도 충돌로 알게 — 잃은 칸을 저장된 줄 알면 안 된다
                "screen_from": 0,
            }
        )
        logger.warning("editor.memo_corrupt ref=%s salvaged=%s", ref, memo is not None)
        try:
            os.link(path, path.with_name(f"{FILE_NAME}{CORRUPT_TAG}{stamp}"))
            write_json(path, _dump(kept))  # 바로 쓴다 — 다음에 읽을 때 번호가 달라지지 않게
        except OSError as exc:
            raise self._unavailable(ref, exc) from None
        return kept

    def peek(self, owner: str, ref: str) -> EditMemo:
        """쓰지 않고 읽기만 — 깨졌거나 읽지 못하면 빈 기록(고치고 알리는 것은 `load` 의 일)."""
        folder = self._folder(owner, ref)
        if folder is None:
            return self._memory.load(owner, ref)
        try:
            memo, whole = _readable(read_json(folder / FILE_NAME))
        except (OSError, ValueError, RecursionError):
            return EditMemo()
        return memo if whole and memo is not None else EditMemo()

    def save(self, owner: str, ref: str, memo: EditMemo) -> None:
        folder = self._folder(owner, ref)
        if folder is None:
            self._memory.save(owner, ref, memo)
            return
        try:
            write_json(folder / FILE_NAME, _dump(memo))
        except OSError as exc:
            raise self._unavailable(ref, exc) from None

    @staticmethod
    def _unavailable(ref: str, exc: OSError) -> EditUnavailable:
        logger.warning("editor.memo_io ref=%s error=%s", ref, type(exc).__name__)
        return EditUnavailable("editor memo")


def _dump(memo: EditMemo) -> dict[str, Any]:
    return memo.model_dump(mode="json", by_alias=True)


def _readable(raw: Any) -> tuple[EditMemo | None, bool]:
    """(읽은 기록, 온전한가). 모르는 칸은 떼고, 읽지 못하는 조각만 빼고 나머지를 살린다."""
    if not isinstance(raw, dict):
        return None, False
    data, whole = copy.deepcopy(raw), True
    if type(data.get("rev")) is not int or data["rev"] < 0:
        data["rev"], whole = 0, False
    while True:
        before = copy.deepcopy(data)
        try:
            return EditMemo.model_validate(data), whole
        except ValidationError as exc:
            errors = exc.errors(include_url=False, include_input=False, include_context=False)
        extra = [e["loc"] for e in errors if e["type"] == "extra_forbidden"]
        if extra:
            bad = set(extra)
        else:
            whole = False
            bad = {e["loc"][:2] if e["loc"][0] in _PIECES else e["loc"][:1] for e in errors}
        for loc in sorted(bad, key=lambda x: [(isinstance(i, int), i) for i in x], reverse=True):
            _remove(data, loc)
        if data == before:  # 뗄 자리를 찾지 못했다
            return None, False


def _remove(data: Any, loc: tuple[Any, ...]) -> None:
    """오류 자리의 값을 지운다. 자리에는 블록 갈래 이름(`paragraph` …)이 끼어 있어 건너뛴다."""
    for step in loc[:-1]:
        if isinstance(data, list) and isinstance(step, int) and step < len(data):
            data = data[step]
        elif isinstance(data, dict) and step in data:
            data = data[step]
    last = loc[-1]
    if isinstance(data, dict):
        data.pop(last, None)
    elif isinstance(data, list) and isinstance(last, int) and last < len(data):
        del data[last]


class InMemoryEditMemo:
    def __init__(self) -> None:
        self._memos: dict[tuple[str, str], str] = {}

    def load(self, owner: str, ref: str) -> EditMemo:
        found = self._memos.get((owner, ref))
        return EditMemo.model_validate_json(found) if found else EditMemo()

    peek = load  # 읽어도 쓰는 것이 없다

    def save(self, owner: str, ref: str, memo: EditMemo) -> None:
        self._memos[(owner, ref)] = memo.model_dump_json(by_alias=True)
