"""표지 그림을 그리는 포트 (ADR 0147). 한 번에 한 장 — 받은 장수와 비용을 부르는 쪽이 센다."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from rra.domain.models.periodical_settings import Palette


class PainterFailed(Exception):
    """그리지 못했다. 글은 화면에 보여도 되는 말이다. `cost_usd` 는 그래도 든(들었을) 비용."""

    def __init__(self, text: str = "", cost_usd: float = 0):
        super().__init__(text)
        self.cost_usd = cost_usd


@dataclass(frozen=True)
class CoverBrief:
    title: str
    subtitle: str
    reason: str
    summaries: Sequence[str] = ()  # 바탕 소식의 우리말 요약
    palette: Palette | None = None  # 바탕색 하나와 강조색 하나를 여기서
    scene: str = ""  # 주인공이 될 물건과 구도. 비면 그림 모델이 소식에서 고른다
    variant: int = 1  # 이 호에서 몇 번째 그림인가 — 같은 주제라도 다른 그림이 나오게


@dataclass(frozen=True)
class PaintedCover:
    data: bytes = field(repr=False)  # 다시 인코딩한 JPEG (메타데이터 없음)
    width: int = 0
    height: int = 0
    cost_usd: float | None = None  # 단가를 모르면 None
    notices: tuple[str, ...] = ()  # 막지 않고 알리는 것


@runtime_checkable
class CoverPainterPort(Protocol):
    @property
    def usd_each(self) -> float | None: ...  # 한 장의 예상 비용. 단가를 모르면 None

    async def paint(self, brief: CoverBrief) -> PaintedCover: ...
