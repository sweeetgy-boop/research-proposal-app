"""정기 보고서의 글을 쓰는 포트 (ADR 0147) — AI 를 부르는 자리는 여기 하나.

모두 `spending` 을 받는다 — 비용 상한에서 멈춘다.

돌려주는 글은 믿지 않는다. 부르는 쪽(`services/periodical_desk`)이 출처·수·이름을 검사해 걸린 문장을
버린다(`rules/periodical_text`). 구현이 스스로 한 번 더 묻는 것은 자유다.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol, runtime_checkable

from rra.domain.models.periodical import CoverTopic, FoundItem, MonthPlan, NewsItem, Period
from rra.domain.models.periodical_content import Content, MonthlyContent
from rra.domain.models.periodical_settings import FieldSpec, Palette


class WriterFailed(Exception):
    """AI 가 답하지 않았거나 쓸 수 없는 답. 글은 화면에 보여도 되는 말이다."""


class CostCapReached(WriterFailed):
    """이번 일의 비용 상한에 닿아 더 묻지 않았다."""


class AiLimitReached(WriterFailed):
    """AI 의 하루 상한이나 호출 한도에 닿았다."""


@dataclass
class Spending:
    """일 하나에 든 AI 비용. 구현은 AI 를 부르기 **전에** `check`, 답을 받으면 `add`."""

    limit_usd: float | None = None
    spent_usd: float = 0
    unpriced: int = 0  # 단가를 몰라 넣지 못한 호출
    estimated: int = 0  # 단가나 사용량을 몰라 넉넉히 어림해 넣은 호출
    # 돈을 낼 때마다 부른다(None 은 값을 모르는 호출)
    paid: Callable[[float | None], None] = field(default=lambda _usd: None, repr=False)

    @property
    def reached(self) -> bool:
        return self.limit_usd is not None and self.spent_usd >= self.limit_usd

    def check(self) -> None:
        if self.reached:
            raise CostCapReached("이번 작업의 AI 비용 상한에 닿아 멈췄습니다.")

    def add(self, usd: float | None) -> None:
        if usd is None:
            self.unpriced += 1
        else:
            self.spent_usd += usd
        self.paid(usd)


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
    parts: Sequence[str] = ()  # 월간 — 이 묶음(`rules/periodical_month_parts`)만. 비면 모두
    have: MonthlyContent | None = None  # 월간 — 이어 쓸 때 이미 있는 글. 고치지 않는다
    written_on: date | None = None  # 쓰는 날 — 이 날 뒤의 일은 아직 일어나지 않았다
    # 분야마다 한 쪽씩 쓸 분야, 쪽의 차례대로. 비면 옛 모양(`news`·`proposals`)으로 쓴다
    fields: Sequence[FieldSpec] = ()
    # 일부를 쓰지 못했을 때 화면에 보일 말 — 쓴 데까지는 돌려준다
    tell: Callable[[str], None] = field(default=lambda _said: None, repr=False)


@runtime_checkable
class PeriodicalWriterPort(Protocol):
    async def summarize(
        self,
        items: Sequence[FoundItem],
        *,
        spending: Spending,
        fields: Sequence[FieldSpec] = (),
    ) -> list[ItemSummary | None]:
        """받은 차례대로, 못 한 것은 None. 길이는 items 와 같다. 담당자가 직접 넣은 자료의 본문도
        이 길로 온다. `fields` 는 나눌 분야 — 비면 설정의 분야 모두."""
        ...

    async def write(self, request: WriteRequest, *, spending: Spending) -> Content:
        """쪽을 채울 글. `Sentence.sources` 는 `request.items` 의 id."""
        ...

    async def plan(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        highlights: int,
        topics: int,
        spending: Spending,
    ) -> MonthPlan:
        """월간 — 이달의 핵심과 심층 주제 후보를 이유와 함께. id 는 부르는 쪽이 다시 매긴다."""
        ...

    async def topics(
        self,
        period: Period,
        items: Sequence[NewsItem],
        *,
        n: int,
        palettes: Sequence[Palette],
        spending: Spending,
    ) -> list[CoverTopic]:
        """표지 주제 후보 n 개와 저마다 어울리는 색 묶음. id 는 부르는 쪽이 다시 매긴다."""
        ...
