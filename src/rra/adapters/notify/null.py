"""알림 기능이 꺼져 있을 때의 자리 표시 — 불러도 아무 일도 하지 않는다 (보낸 것 없음 = 빈 목록)."""

from __future__ import annotations

from typing import Any


class NoNotifier:
    mail_ready = False

    async def notify(self, notification: Any) -> list[Any]:
        return []

    async def drain(self) -> int:
        return 0

    async def close(self, grace: float | None = None) -> int:
        return 0
