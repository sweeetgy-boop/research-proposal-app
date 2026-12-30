"""연구보고서 작업 하나의 AI 호출 — 상한과 함께 부르기 (ADR 0137)."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Iterable
from dataclasses import dataclass
from typing import Any


class CallLimit(Exception):
    """작업 하나의 AI 호출 상한에 닿았다."""


@dataclass
class Budget:
    """남은 호출 — 넘으면 멈춘다."""

    left: int
    used: int = 0
    silent: int = 0  # 견주는 AI 가 잇달아 답하지 않은 수 — 본문을 쓰는 AI 와 따로 센다

    def take(self) -> None:
        if self.left <= 0:
            raise CallLimit
        self.left -= 1
        self.used += 1

    def more(self, calls: int) -> None:
        """한 번 물은 것에 더 든 호출 — 꼴이 틀려 다시 물은 것, 다른 모델이 대신한 것."""
        if calls > 0:
            self.left -= calls
            self.used += calls


async def together(jobs: Iterable[Coroutine[Any, Any, Any]]) -> list[Any]:
    """모두 끝날 때까지 — 하나가 멈추면(취소·호출 상한) 나머지도 멈춘다."""
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(j) for j in jobs]
    except BaseExceptionGroup as group_error:
        found: BaseException = group_error
        while isinstance(found, BaseExceptionGroup):
            found = found.exceptions[0]
        raise found from None
    return [t.result() for t in tasks]
