"""정기 보고서 자료원의 시험 대역 (ADR 0147) — 진짜 어댑터와 같은 계약 시험을 지난다."""

from __future__ import annotations

from collections.abc import Sequence

from rra.domain.models.periodical import FoundItem, SourceFind


class FakePeriodicalSource:
    def __init__(
        self,
        id: str,
        lanes: Sequence[str],
        items: Sequence[FoundItem] = (),
        *,
        fail: str | None = None,
        capped: bool = False,
    ):
        self.id, self.lanes = id, tuple(lanes)
        self.items, self.fail, self.capped = list(items), fail, capped
        self.asked: list[tuple[str, object]] = []

    async def find(self, lane, period, fields) -> SourceFind:
        if lane not in self.lanes:
            return SourceFind()
        self.asked.append((lane, period))
        return SourceFind(
            items=[] if self.fail else [i for i in self.items if i.lane == lane],
            asked=[self.id],
            failed=[{"source": self.id, "reason": self.fail}] if self.fail else [],
            capped=[self.id] if self.capped else [],
        )

    async def read(self, item) -> str:
        if self.fail or item.source != self.id:
            return ""
        return next((i.text for i in self.items if i.url == item.url), "")
