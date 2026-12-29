"""편집 화면의 충돌 규칙 (ADR 0132) — 순수 함수. 자동 저장 기록(`EditMemo`)의 번호를 다룬다.

- 번호 `rev` 는 내용이 바뀔 때마다 1씩 늘고 줄지 않는다. 화면은 열 때 받은 `rev` 를 `base_rev` 로
  보낸다 — 다르면 그 사이 다른 화면이 저장한 것이다. 덮어쓰지 않는다.
- **같은 화면의 저장끼리는 부딪히지 않는다**: 화면마다 `screen`(임의 글자)·`seq`(순번)를 보낸다.
  응답을 잃어 옛 `base_rev` 로 다시 보내도, 그 뒤의 저장이 모두 같은 화면 것이면 받는다. 늦게
  도착한 옛 저장(순번이 이미 받은 것 이하)은 버린다.
- 새 버전이 생겼는데 고칠 수 있는 칸의 글이 그대로면(그림이 붙음 …) 기록을 새 버전 위로 옮긴다
  (`moved`). 글이 다르면 남은 글(`leftover`)로 두고 비운다(`set_aside`) — 버리지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum

from rra.domain.models.edit_doc import (
    EditBlock,
    EditCell,
    EditLeftover,
    EditMemo,
    LastSave,
    LeftoverCell,
)
from rra.domain.rules.edit_map import block_id, renumber, text_of


class Turn(StrEnum):
    TAKE = "take"  # 받는다
    LATE = "late"  # 같은 화면의 늦게 도착한 옛 저장 — 버린다
    CONFLICT = "conflict"  # 다른 화면이 먼저 저장했다


def judge(memo: EditMemo, *, base_rev: int, screen: str = "", seq: int = 0) -> Turn:
    """같은 버전 위에서 이 저장을 받을 것인가."""
    same = bool(screen) and screen == memo.screen
    if same and seq and seq <= memo.seq:
        return Turn.LATE
    if base_rev == memo.rev:
        return Turn.TAKE
    if same and memo.screen_from <= base_rev < memo.rev:
        return Turn.TAKE
    return Turn.CONFLICT


def _by(memo: EditMemo, screen: str, seq: int) -> dict[str, object]:
    same = bool(screen) and screen == memo.screen
    return {
        "screen": screen,
        "screen_from": memo.screen_from if same else memo.rev,
        "seq": max(seq, memo.seq) if same else seq,
    }


def written(
    memo: EditMemo,
    cells: Mapping[str, Sequence[EditBlock]],
    *,
    version: int,
    now: str,
    screen: str = "",
    seq: int = 0,
) -> EditMemo:
    """자동 저장을 받은 뒤의 기록. 내용이 같으면 번호는 그대로다."""
    now_cells = {k: list(v) for k, v in cells.items()}
    changed = now_cells != memo.cells
    return memo.model_copy(
        update={
            **_by(memo, screen, seq),
            "rev": memo.rev + 1 if changed else memo.rev,
            "base_version": version,
            "cells": now_cells,
            "saved_at": now if changed else memo.saved_at,
        }
    )


def stored(
    memo: EditMemo,
    *,
    version: int,
    from_version: int,
    ids: Mapping[str, str],
    now: str,
    screen: str = "",
    seq: int = 0,
) -> EditMemo:
    """버전으로 저장한 뒤의 기록 — 자동 저장해 둔 칸은 비우고 번호를 올린다."""
    return memo.model_copy(
        update={
            **_by(memo, screen, seq),
            "rev": memo.rev + 1,
            "base_version": version,
            "cells": {},
            "saved_at": now,
            "last_save": LastSave(
                screen=screen, from_version=from_version, version=version, id_map=dict(ids)
            ),
        }
    )


def moved(memo: EditMemo, ids: Mapping[str, str], version: int) -> EditMemo:
    """글이 같은 새 버전 위로 옮긴다 — 문단 번호의 버전만 바뀌고 `rev` 는 그대로."""
    return memo.model_copy(update={"base_version": version, "cells": renumber(memo.cells, ids)})


def set_aside(memo: EditMemo, cells: Mapping[str, EditCell], version: int) -> EditMemo:
    """자동 저장해 둔 칸을 남은 글로 옮기고 비운다. 남길 것이 없으면 버전만 맞춘다."""
    if not memo.cells:
        return memo.model_copy(update={"base_version": version})
    left = EditLeftover(
        base_version=memo.base_version,
        saved_at=memo.saved_at,
        cells=[
            LeftoverCell(key=k, title=cells[k].title if k in cells else "", text=text_of(blocks))
            for k, blocks in memo.cells.items()
        ],
    )
    return _emptied(memo, version, left)


def cleared(memo: EditMemo, version: int) -> EditMemo:
    """버리기 — 자동 저장해 둔 칸과 남은 글을 모두 비운다."""
    return _emptied(memo, version, None)


def taken_over(
    memo: EditMemo, cells: Mapping[str, Sequence[EditBlock]], version: int, saved_at: str
) -> EditMemo:
    """기존 ④ 화면이 임시 저장을 바꿨다 — 그 글을 이어받고 번호를 올린다(열려 있던 편집 화면은
    충돌로 안다)."""
    out = _emptied(memo, version, memo.leftover)
    return out.model_copy(
        update={"cells": {k: list(v) for k, v in cells.items()}, "saved_at": saved_at}
    )


def _emptied(memo: EditMemo, version: int, leftover: EditLeftover | None) -> EditMemo:
    return memo.model_copy(
        update={
            "rev": memo.rev + 1,
            "base_version": version,
            "cells": {},
            "saved_at": "",
            "screen": "",
            "screen_from": 0,
            "leftover": leftover,
        }
    )


def moved_ids(cells: Sequence[EditCell], old: int, new: int) -> dict[str, str]:
    """글이 같은 두 버전 사이의 번호 표 — 버전 숫자만 다르다."""
    out: dict[str, str] = {}
    for cell in cells:
        head, tail = block_id(old, cell.key, 0)[:-1], block_id(new, cell.key, 0)[:-1]
        for b in cell.blocks:
            if b.id.startswith(tail):
                out[head + b.id[len(tail) :]] = b.id
    return out
