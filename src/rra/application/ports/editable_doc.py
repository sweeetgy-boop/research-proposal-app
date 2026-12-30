"""편집 화면이 다루는 문서 하나 (ADR 0132) — 제안서·작업 문서가 같은 약속을 지킨다.

구현은 `rra.adapters.editing`(제안서·서식 작업 문서·가짜). 셋이 같은 시험
(`tests/application/test_editable_doc_port.py`)을 지난다. 구현은 저장소에 직접 쓰지 않는다 — 기존
저장 길(제안서 작업 사본·`apply_edits`·`revert`, 작업 문서 저장 규칙 + `save_doc`)만 부른다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from rra.domain.models.edit_doc import EditBlock, EditCell, EditDoc, EditMemo, EditNotice

# 작업 문서의 저장 규칙 — (지금 문서, 새 내용) → 저장할 내용. 받지 않으면 예외(부른 쪽의 것)
ContentGuard = Callable[[Any, dict[str, Any]], dict[str, Any]]


class EditConflict(ValueError):
    """다른 화면이 먼저 저장했다 — 아무것도 덮어쓰지 않았다."""

    def __init__(
        self,
        kind: str,
        *,
        version: int,
        rev: int,
        base_version: int,
        saved_at: str = "",
        by: str = "unknown",
        cells: Sequence[tuple[str, str]] = (),
    ):
        super().__init__("다른 화면에서 고쳤습니다. 내 글은 지우지 않았습니다.")
        self.kind, self.version, self.rev, self.base_version = kind, version, rev, base_version
        self.saved_at, self.by, self.cells = saved_at, by, list(cells)


class EditMissing(LookupError):
    """없는 문서·없는 버전."""


class EditUnsupported(ValueError):
    """이 화면에서 아직 열 수 없는 문서 종류."""


class EditClosed(ValueError):
    """지금은 고칠 수 없다(작성·검토 중 …) — 메시지는 화면 문구."""


class EditRaced(ValueError):
    """읽은 뒤 저장하기 전에 다른 저장이 끼어들었다."""


class EditRefused(ValueError):
    """기존 저장 규칙이 받지 않았다 — 메시지는 화면 문구."""


class EditUnavailable(RuntimeError):
    """자동 저장 기록을 지금 읽거나 쓰지 못한다(디스크 등) — 깨진 것이 아니다. 잠시 뒤 다시."""


@dataclass(frozen=True)
class EditBase:
    """저장된 버전 하나. `doc` 은 작업 사본을 얹지 않은 것, `raw` 는 구현만 아는 원본."""

    doc: EditDoc
    raw: Any = None
    by: str = "unknown"  # 이 버전을 만든 쪽 — person·ai·unknown

    def cells(self) -> dict[str, EditCell]:
        return {c.key: c for c in self.doc.cells}


@dataclass(frozen=True)
class EditChange:
    """바뀐 칸을 저장할 모양으로 옮긴 것 — `cells` 는 실제로 바뀐 칸만(다듬은 블록)."""

    cells: dict[str, list[EditBlock]]
    notices: list[EditNotice] = field(default_factory=list)
    payload: Any = None  # 구현만 아는 저장 값


@dataclass(frozen=True)
class Outside:
    """기존 화면이 같은 자리에 둔 임시 저장. `cells` 는 지금 버전과 다른 칸.

    `late_from` 이 있으면 그 사이 글이 바뀐 옛 버전(그 번호)을 고친 것이라 지금 글 위에 얹지
    않는다 — `cells` 는 그 버전에서 고친 칸이다."""

    cells: dict[str, list[EditBlock]]
    saved_at: str = ""
    late_from: int = 0


@runtime_checkable
class EditableDocPort(Protocol):
    shares_working: bool  # 기존 화면과 임시 저장을 함께 쓰는가 (제안서)

    def handles(self, ref: str) -> bool:
        """이 구현이 맡는 번호 꼴인가."""
        ...

    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase:
        """저장된 버전(기본은 지금 것). 없으면 EditMissing, 못 다루는 종류면 EditUnsupported."""
        ...

    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange:
        """고친 칸 → 저장할 모양 (저장하지 않는다). 꼴이 맞지 않으면 `edit_map.CellRejected`.
        결과의 `cells` 를 다시 넣어도 같은 결과가 나온다."""
        ...

    def show(self, base: EditBase, change: EditChange) -> EditDoc:
        """고친 칸을 얹은 문서 (그림 자리까지)."""
        ...

    async def outside(self, owner: str, ref: str, base: EditBase) -> Outside | None:
        """기존 화면의 임시 저장. 없거나 함께 쓰지 않으면 None."""
        ...

    async def mirror(self, owner: str, ref: str, base: EditBase, change: EditChange) -> None:
        """자동 저장을 기존 임시 저장 자리에도 둔다(바뀐 칸이 없으면 지운다). 함께 쓰지 않는
        문서는 아무것도 하지 않는다."""
        ...

    async def save(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        change: EditChange,
        *,
        note: str = "",
        guard: ContentGuard | None = None,
    ) -> int:
        """새 버전으로 저장 → 버전 번호(바뀐 것이 없으면 지금 번호). EditClosed·EditRaced·
        EditRefused."""
        ...

    async def restore(
        self,
        owner: str,
        ref: str,
        base: EditBase,
        version: int,
        *,
        guard: ContentGuard | None = None,
    ) -> int:
        """그 버전의 내용으로 새 버전을 만든다 → 버전 번호. 기록은 지우지 않는다."""
        ...


@runtime_checkable
class OwnSavePort(Protocol):
    """저장할 때 제 기록도 함께 고치는 문서(연구보고서의 확인할 숫자·판의 이름)의 저장 길. 그 기능의
    서비스가 그대로 지킨다. 결과에서는 `version` 만 쓴다."""

    def closed(self, owner: str, ref: str) -> str:
        """지금 고칠 수 없는 까닭(화면 문구). 고칠 수 있으면 빈 글."""
        ...

    def earlier(self, doc: Any, /) -> Any:
        """저장된 앞 판에서 글을 찾는 것 — 그 종류의 칸 표(`Layout.settle`)만 뜻을 안다. 저장할 때와
        같은 답이 미리 보여야 한다."""
        ...

    def save(
        self, owner: str, ref: str, /, *, base_version: int, content: Mapping[str, Any]
    ) -> Any:
        """기다리는 지점이 없다 — `closed` 를 본 뒤 저장까지 다른 일이 끼어들지 않는다."""
        ...

    async def restore(self, owner: str, ref: str, /, *, base_version: int, version: int) -> Any: ...


@runtime_checkable
class EditMemoPort(Protocol):
    """자동 저장 기록 — 제안서·문서 폴더의 새 파일 하나."""

    def load(self, owner: str, ref: str) -> EditMemo:
        """없으면 빈 기록. 깨졌으면 원본을 따로 남기고 살릴 수 있는 데까지 살린 기록(`broken`) —
        번호는 전에 준 어떤 번호와도 겹치지 않는다. 읽지 못하면(디스크 오류) EditUnavailable."""
        ...

    def save(self, owner: str, ref: str, memo: EditMemo) -> None:
        """쓰지 못하면 EditUnavailable."""
        ...
