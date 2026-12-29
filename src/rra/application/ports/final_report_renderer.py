"""연구보고서 → 한글 파일(HWPX) 포트 (ADR 0138).

`numbered` 는 같은 `report`·`layout` 으로 부른 `rules/report_layout.number` 의 결과 — 화면과 파일의
번호가 같다. `images` 는 `FigureBlock.image`(sha256) → PNG·JPEG 바이트. 없는 그림은 제목만 나가고
알린다. 동기 함수다(부르는 쪽이 `to_thread`).

`notices` 는 문서에 넣지 못했거나 사람이 확인할 것이다. `message` 는 화면에 그대로 보일 문구
(`domain/rules/report_notices`). 만들 수 없으면 `RenderRejected` — 메시지에 보고서 글을 넣지 않는다.

구현 `adapters/rendering/final_report_hwpx.FinalReportHwpxRenderer`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.rules.report_layout import Numbered
from rra.domain.rules.report_notices import RenderNotice

__all__ = ["FinalReportRendererPort", "RenderNotice", "RenderedReport"]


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
