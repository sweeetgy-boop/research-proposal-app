"""확인한 과제 분야의 저장 포트 (ADR 0122).

과제마다 한 건(`FieldMark`), 지우면 없다. 구현은 파일(`adapters/outcomes/field_store.py`,
`data/outcomes/fields/` 700/600)과 메모리(`adapters/fake/outcomes` — 가짜 모드·시험). 권한 판정은
하지 않는다(진입점이 `own_project` 로 먼저 본다).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Protocol, runtime_checkable

from rra.domain.models.research_field import FieldMark

FIELD_UNREADABLE = "과제 분야를 읽거나 저장하지 못했습니다. 잠시 뒤 다시 시도해 주십시오."


class FieldStoreUnreadable(RuntimeError):
    """디스크 오류로 읽거나 쓰지 못했다. 메시지에 경로·내용을 넣지 않는다."""

    def __init__(self, message: str = FIELD_UNREADABLE) -> None:
        super().__init__(message)


@runtime_checkable
class OutcomeFieldStorePort(Protocol):
    def get(self, owner: str, project_id: str) -> FieldMark | None:
        """그 과제의 확인값. 없거나 꼴이 아닌 키면 None. 깨진 파일은 옆으로 옮기고 None —
        다시 확인하면 된다."""
        ...

    def put(self, owner: str, mark: FieldMark) -> None:
        """확인값을 둔다(있으면 바꾼다). 꼴이 아닌 키는 ValueError."""
        ...

    def delete(self, owner: str, project_id: str) -> bool:
        """지운다. 없으면 False."""
        ...

    def prune(self, owner: str, keep: Collection[str]) -> int:
        """`keep` 에 없는 과제의 확인값을 지운다 → 지운 수."""
        ...
