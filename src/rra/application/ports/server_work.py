"""서버에서 지금 도는 큰 작업 (ADR 0147·0153) — 예약 실행이 끝나기를 기다린다."""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

# generate 는 제안서와 연구보고서, periodical 은 사람이 화면에서 만드는 정기 보고서
ServerWork = Literal["backup", "deploy", "generate", "periodical"]


@runtime_checkable
class ServerWorkPort(Protocol):
    def running(self) -> set[ServerWork]:
        """보기만 한다. 알 수 없으면 도는 것이 없다고 본다 — 배려이지 잠금이 아니다."""
        ...
