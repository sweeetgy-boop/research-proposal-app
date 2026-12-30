"""정기 보고서의 글을 쓰는 포트 (ADR 0147) — AI 를 부르는 자리는 여기 하나.

돌려주는 글은 믿지 않는다. 부르는 쪽(`services/periodical_desk`)이 출처·수·이름을 검사해 걸린 문장을
버린다(`rules/periodical_text`). 구현이 스스로 한 번 더 묻는 것은 자유다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from rra.domain.models.periodical import CoverTopic, FoundItem, MonthPlan, NewsItem, Period
from rra.domain.models.periodical_content import Content
from rra.domain.models.periodical_settings import Palette


class WriterFailed(Exception):
    """AI 가 답하지 않았거나 쓸 수 없는 답. 글은 화면에 보여도 되는 말이다."""


@dataclass(frozen=True)
class ItemSummary:
    summary: str  # 우리말 한두 문장
    field: str = ""  # 분야 id
    related: bool = True  # False 면 철도 연구와 무관 — 목록에서 뺀다


@dataclass(frozen=True)
class WriteRequest:
    period: Period
    items: Sequence[NewsItem]  # 고른 소식
    texts: Mapping[str, str] = field(default_factory=dict, repr=False)  # 소식 id → 다시 읽은 글
    lead: str = ""  # 핵심 기사로 고른 소식. 비면 고른다
    plan: MonthPlan | None = None  # 월간 — 고른 핵심과 심층 주제


@runtime_checkable
class PeriodicalWriterPort(Protocol):
    async def summarize(self, items: Sequence[FoundItem]) -> list[ItemSummary | None]:
        """받은 차례대로, 못 한 것은 None. 길이는 items 와 같다. 담당자가 직접 넣은 자료의 본문도
        이 길로 온다."""
        ...

    async def write(self, request: WriteRequest) -> Content:
        """쪽을 채울 글. `Sentence.sources` 는 `request.items` 의 id."""
        ...

    async def plan(
        self, period: Period, items: Sequence[NewsItem], *, highlights: int, topics: int
    ) -> MonthPlan:
        """월간 — 이달의 핵심과 심층 주제 후보를 이유와 함께. id 는 부르는 쪽이 다시 매긴다."""
        ...

    async def topics(
        self, period: Period, items: Sequence[NewsItem], *, n: int, palettes: Sequence[Palette]
    ) -> list[CoverTopic]:
        """표지 주제 후보 n 개와 저마다 어울리는 색 묶음. id 는 부르는 쪽이 다시 매긴다."""
        ...
