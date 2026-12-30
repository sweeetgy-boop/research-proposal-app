"""편집 화면의 충돌 규칙 (ADR 0132) — 순수 함수. 자동 저장 기록(`EditMemo`)의 번호를 다룬다.

- 번호 `rev` 는 내용이 바뀔 때마다 1씩 늘고 줄지 않는다. 화면은 열 때 받은 `rev` 를 `base_rev` 로
  보낸다 — 다르면 그 사이 다른 화면이 저장한 것이다. 덮어쓰지 않는다.
- **같은 화면의 저장끼리는 부딪히지 않는다**: 화면마다 `screen`(임의 글자)·`seq`(순번)를 보낸다.
  응답을 잃어 옛 `base_rev` 로 다시 보내도, 그 뒤의 저장이 모두 같은 화면 것이면 받는다. 늦게
  도착한 옛 저장(순번이 이미 받은 것 이하)은 버린다.
- 새 버전이 생겼는데 고칠 수 있는 칸의 글이 그대로면(그림이 붙음 …) 기록을 새 버전 위로 옮긴다
  (`moved`). 글이 다르면 남은 글(`leftover`)에 쌓고 비운다(`set_aside`) — 버리지 않는다. 상한을
  넘으면 가장 오래된 두 묶음을 합친다. 지우는 것은 사람의 버리기(`cleared`)뿐이다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import StrEnum

from rra.domain.models.edit_doc import (
    EditBlock,
    EditCell,
    EditLeftover,
    EditMemo,
    EditNotice,
    LastSave,
    LeftoverCell,
)
from rra.domain.rules.edit_map import block_id, renumber, text_of

MAX_LEFTOVER = 20  # 남은 글 묶음 수 — 넘으면 오래된 것끼리 합친다


class Turn(StrEnum):
    TAKE = "take"  # 받는다
    LATE = "late"  # 같은 화면의 늦게 도착한 옛 저장·재시도 — 받지 않고 그렇게 알린다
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
            "outside": {
                k: t for k, t in memo.outside.items() if text_of(now_cells.get(k, [])) == t
            },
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
            "outside": {},
            "broken": False,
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
    return _emptied(memo, version, _piled(memo, list(memo.cells), cells))


def dropped_outside(memo: EditMemo, cells: Mapping[str, EditCell], version: int) -> EditMemo:
    """기존 ④ 화면이 임시 저장을 버렸다 — ④ 가 둔 글은 그대로 버려지고, 이 화면에서 쓴 글은 남은
    글로 간다."""
    keys = [k for k, v in memo.cells.items() if text_of(v) != memo.outside.get(k)]
    return _emptied(memo, version, _piled(memo, keys, cells))


def taken_over(
    memo: EditMemo,
    theirs: Mapping[str, Sequence[EditBlock]],
    cells: Mapping[str, EditCell],
    version: int,
    saved_at: str,
) -> EditMemo:
    """기존 ④ 화면이 임시 저장을 바꿨다 — 그 글을 이어받고 번호를 올린다(열려 있던 편집 화면은
    충돌로 안다). 거기 없거나 글이 다른 우리 칸은 남은 글로 간다(④ 가 전에 둔 글을 고친 것은
    아니다). 굵게만 바꾼 칸은 ④ 의 파일에 나타나지 않으므로 그대로 둔다.

    ④ 는 불러온 글을 함께 돌려보내기도 한다 — 이미 우리 기록에 있던 같은 글은 ④ 의 글(`outside`)이
    아니라 여기서 쓴 글로 남는다."""
    same = {
        k for k, v in theirs.items() if k in memo.cells and text_of(memo.cells[k]) == text_of(v)
    }
    ours = {k for k in same if k not in memo.outside}
    now = {k: text_of(c.blocks) for k, c in cells.items()}
    kept = {k: v for k, v in memo.cells.items() if k not in theirs and text_of(v) == now.get(k, "")}
    lost = [
        k
        for k, v in memo.cells.items()
        if k not in kept
        and (k not in theirs or text_of(theirs[k]) != text_of(v))
        and text_of(v) != memo.outside.get(k)
    ]
    return _emptied(memo, version, _piled(memo, lost, cells)).model_copy(
        update={
            "cells": kept | {k: list(memo.cells[k] if k in same else v) for k, v in theirs.items()},
            "outside": {k: text_of(v) for k, v in theirs.items() if k not in ours},
            "saved_at": saved_at,
        }
    )


def left_behind(
    memo: EditMemo,
    theirs: Mapping[str, Sequence[EditBlock]],
    cells: Mapping[str, EditCell],
    written_on: int,
    saved_at: str,
) -> EditMemo:
    """기존 ④ 화면이 옛 버전을 고쳐 둔 글 — 그 사이 저장된 글을 덮지 않게 얹지 않고 남은 글로
    둔다. 여기서 쓰던 글은 그대로다."""
    from_them = memo.model_copy(
        update={
            "cells": {k: list(v) for k, v in theirs.items()},
            "base_version": written_on,
            "saved_at": saved_at,
        }
    )
    pile = _piled(from_them, list(theirs), cells)
    if pile == memo.leftover:
        return memo
    return memo.model_copy(update={"rev": memo.rev + 1, "leftover": pile})


def cleared(memo: EditMemo, version: int, *, what: str = "all", entry: str = "") -> EditMemo:
    """사람이 버린다 — `what`: all(자동 저장해 둔 글과 남은 글)·working·leftover(`entry` 가 있으면
    그 묶음만)."""
    rest = [x for x in memo.leftover if entry and x.id != entry]
    if what == "leftover":
        return memo.model_copy(update={"rev": memo.rev + 1, "leftover": rest, "broken": False})
    left = memo.leftover if what == "working" else []
    return _emptied(memo, version, left).model_copy(update={"broken": False})


def notices(memo: EditMemo) -> list[EditNotice]:
    """기록에 대해 화면에 알릴 것."""
    out: list[EditNotice] = []
    if memo.broken:
        out.append(
            EditNotice(
                code="memo_unreadable",
                message="자동 저장해 둔 글의 일부를 읽지 못했습니다. 저장된 버전은 그대로이고, "
                "읽지 못한 기록은 서버에 따로 남겨 두었습니다.",
            )
        )
    if len(memo.leftover) >= MAX_LEFTOVER:
        out.append(
            EditNotice(
                code="leftover_many",
                message="저장하지 않은 이전 글이 많이 쌓였습니다. 확인하고 필요 없는 것은 지워 "
                "주십시오.",
            )
        )
    return out


def _piled(memo: EditMemo, keys: Sequence[str], cells: Mapping[str, EditCell]) -> list:
    """남은 글 목록에 `keys` 칸을 한 묶음으로 더한 것. 지금 버전과 같은 글·이미 있는 글은 뺀다."""
    have = {(c.key, c.text) for x in memo.leftover for c in x.cells}
    add = []
    for key in keys:
        text, cell = text_of(memo.cells[key]), cells.get(key)
        if not text or (key, text) in have or (cell and text_of(cell.blocks) == text):
            continue
        add.append(LeftoverCell(key=key, title=cell.title if cell else "", text=text))
    if not add:
        return list(memo.leftover)
    new = EditLeftover(
        id=f"l{memo.rev}", base_version=memo.base_version, saved_at=memo.saved_at, cells=add
    )
    pile = [new, *memo.leftover]
    while len(pile) > MAX_LEFTOVER:
        oldest = pile.pop()
        pile[-1] = pile[-1].model_copy(update={"cells": [*pile[-1].cells, *oldest.cells]})
    return pile


def _emptied(memo: EditMemo, version: int, leftover: Sequence[EditLeftover]) -> EditMemo:
    return memo.model_copy(
        update={
            "rev": memo.rev + 1,
            "base_version": version,
            "cells": {},
            "outside": {},
            "saved_at": "",
            "screen": "",
            "screen_from": 0,
            "leftover": list(leftover),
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
