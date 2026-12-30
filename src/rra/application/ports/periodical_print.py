"""정기 보고서를 찍는 포트 셋 (ADR 0147).

`PeriodicalPagesPort` 가 만든 HTML 하나를 화면 미리보기와 PDF 가 함께 쓴다. 한글 파일은 고쳐
쓰기용이라 따로 그린다. 셋 다 `PeriodicalSheet` 의 글을 옮기기만 한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from rra.domain.models.periodical import Overflow
from rra.domain.models.periodical_sheet import PeriodicalSheet


class PrintFailed(Exception):
    """만들지 못했다. 글은 화면에 보여도 되는 말이다."""


@dataclass(frozen=True)
class Printed:
    pdf: bytes = field(repr=False)
    overflows: tuple[Overflow, ...] = ()  # 넘친 칸 — 글자를 줄이지 않고 알린다
    lead_lines: int = 0  # 주간 핵심 기사 본문이 찍힌 줄 수. 재지 않았으면 0


@runtime_checkable
class PeriodicalPagesPort(Protocol):
    def html(self, sheet: PeriodicalSheet, cover: bytes) -> str:
        """그림·글꼴까지 든 온전한 HTML 하나(바깥 주소를 부르지 않는다). 넘침을 잴 칸에는
        `data-slot="<rules/periodical_layout.slots 의 이름>"` 을 단다."""
        ...

    def missing(self, sheet: PeriodicalSheet) -> list[str]:
        """글꼴에 없어 찍히지 않는 글자 — 한 글자씩."""
        ...


@runtime_checkable
class PeriodicalPrinterPort(Protocol):
    async def pdf(self, html: str) -> Printed: ...


@runtime_checkable
class PeriodicalHwpxPort(Protocol):
    def render(self, sheet: PeriodicalSheet, cover: bytes) -> bytes: ...
