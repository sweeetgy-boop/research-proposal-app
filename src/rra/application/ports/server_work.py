"""서버에서 지금 도는 백업·배포 (ADR 0147) — 예약 실행이 끝나기를 기다린다."""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

ServerWork = Literal["backup", "deploy"]


@runtime_checkable
class ServerWorkPort(Protocol):
    def running(self) -> set[ServerWork]:
        """알 수 없으면 도는 것이 없다고 본다 — 기다림은 상한이 있는 배려이지 잠금이 아니다."""
        ...
