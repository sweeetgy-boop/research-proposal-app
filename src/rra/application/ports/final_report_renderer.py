"""연구보고서 한글 파일 포트 (ADR 0137·0138).

구현은 어댑터에 있다. 동기 함수다 — 부르는 쪽이 `asyncio.to_thread` 로 돌린다. 무엇을 쓸지는
내용(`FinalReport`)과 구성(`ReportLayout`)·번호(`Numbered`)가 정한다. 만들 수 없으면
`ports/renderer.RenderRejected`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.rules.report_layout import Numbered


@dataclass(frozen=True)
class RenderNotice:
    code: str
    message: str  # 화면에 그대로 보일 문구
    count: int = 0
    names: tuple[str, ...] = ()


@dataclass(frozen=True)
class RenderedReport:
    data: bytes
    notices: tuple[RenderNotice, ...] = ()


@runtime_checkable
class FinalReportRendererPort(Protocol):
    def render(
        self,
        report: FinalReport,
        layout: ReportLayout,
        numbered: Numbered,
        images: Mapping[str, bytes],
    ) -> RenderedReport: ...
