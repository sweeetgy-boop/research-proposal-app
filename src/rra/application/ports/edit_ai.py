"""고른 문단을 AI 로 고칠 때의 바깥 (ADR 0134) — 읽기만 한다. 저장하는 길은 여기에 없다.

구현: 문서 = `EditableDocPort` 의 구현들(읽는 부분만 쓴다), 근거 = `rra.adapters.editing.grounds`,
AI = `ArgonFirst`(외부 먼저, 오류일 때만 로컬 — 조립의 `parts.ask("editor")`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from rra.application.ports.editable_doc import EditBase, EditChange
from rra.domain.models.edit_doc import EditBlock, EditDoc, EditMemo


@dataclass(frozen=True)
class Ground:
    """문단에 이어진 근거 자료 하나의 글. internal = 사내 자료."""

    text: str
    internal: bool = False


@runtime_checkable
class EditReaderPort(Protocol):
    """`EditableDocPort` 가운데 읽는 부분."""

    def handles(self, ref: str) -> bool: ...

    async def read(self, owner: str, ref: str, version: int | None = None) -> EditBase: ...

    def convert(self, base: EditBase, cells: Mapping[str, Sequence[EditBlock]]) -> EditChange: ...

    def show(self, base: EditBase, change: EditChange) -> EditDoc: ...


@runtime_checkable
class EditMemoReaderPort(Protocol):
    def peek(self, owner: str, ref: str) -> EditMemo:
        """자동 저장 기록을 **아무것도 쓰지 않고** 읽는다. 읽을 수 없으면 빈 기록."""
        ...


@runtime_checkable
class GroundsPort(Protocol):
    def handles(self, ref: str) -> bool: ...

    async def grounds(self, owner: str, ref: str, base: EditBase) -> dict[str, list[Ground]] | None:
        """{문단 번호: 그 문단이 인용한 자료의 글}. 이 문서를 보는 사람이 볼 수 없는 자료는 뺀다.
        None = 문단의 근거를 적어 두지 않는 문서(어느 글이 사내에서 왔는지 알 수 없다)."""
        ...


@runtime_checkable
class EditAiPort(Protocol):
    async def ask(
        self,
        prompt: str,
        *,
        system: str,
        check: Callable[[str], tuple[Any, str | None]],
        max_tokens: int | None = None,
    ) -> Any:
        """`value`(check 가 돌려준 값, 못 받았으면 None)를 가진 결과."""
        ...
