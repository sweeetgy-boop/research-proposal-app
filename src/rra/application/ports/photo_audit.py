"""주간 사진 점검 포트 (ADR 0144) — 읽기만 한다. 사진을 고치거나 지우는 메서드를 두지 않는다.
구현은 adapters/backup/photo_audit.py."""

from __future__ import annotations

from typing import NamedTuple, Protocol, runtime_checkable

from rra.domain.rules.photo_audit import PhotoAuditState, Side


class PhotoPlaces(NamedTuple):
    keys: list[str]  # 원본·백업·목록에 있는 모든 사진의 자리(`rules.photo_key`), 이름순
    listed: frozenset[str]  # 남은 사본의 목록에 있는 사진 — 백업에 있어야 한다
    stored: int  # 백업 창고에 있는 사진 수
    has_source: bool  # 원본 사진 폴더가 있다
    broken_lists: int  # 읽히지 않는 목록의 수
    backed_up: bool = True  # 백업도 본다 — False 면 자동 백업이 꺼져 있어 원본만 본다 (ADR 0154)


@runtime_checkable
class PhotoAuditPort(Protocol):
    async def places(self) -> PhotoPlaces:
        """폴더가 없으면 빈 것, 있는데 못 읽으면 OSError. 읽히지 않는 목록은 수만 센다."""
        ...

    async def look(self, key: str) -> tuple[Side, Side]:
        """그 사진의 (원본, 백업) — 파일을 끝까지 읽는다. 없는 것은 빈 Side, 읽지 못한 파일은
        `rules.UNREADABLE`."""
        ...

    async def daily_doubtful(self) -> int:
        """마지막 백업이 적어 둔, 기록과 맞지 않는 사진 수. 적힌 것이 없으면 0."""
        ...


@runtime_checkable
class PhotoAuditStatePort(Protocol):
    def load(self) -> PhotoAuditState: ...

    def save(self, state: PhotoAuditState) -> None: ...


@runtime_checkable
class PhotosInUse(Protocol):
    def __call__(self) -> frozenset[str]:
        """지금 있는 제안서가 쓰는 사진의 자리 (제안서 파일을 읽는다)."""
        ...


@runtime_checkable
class WorkInProgress(Protocol):
    def __call__(self) -> bool:
        """작성·검토·그림 등 생성 중인 것이 있는가 (파일을 읽는다)."""
        ...
