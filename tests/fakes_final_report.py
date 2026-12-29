"""연구보고서 렌더러의 가짜 (ADR 0138) — 한글 파일 대신 글을 이어 붙인 바이트.

진짜와 같은 포트 계약 시험(`tests/adapters/test_final_report_renderer_contract.py`)을 지난다.
"""

from __future__ import annotations

from collections.abc import Mapping

from rra.application.ports.final_report_renderer import RenderedReport
from rra.application.ports.renderer import RenderRejected
from rra.domain.models.final_report import FigureBlock, FinalReport
from rra.domain.models.final_report_settings import ReportLayout
from rra.domain.rules import report_layout
from rra.domain.rules.report_layout import Numbered
from rra.domain.rules.report_notices import notice


class FakeFinalReportRenderer:
    def __init__(self, *, fail: str = ""):
        self.fail = fail
        self.calls: list[FinalReport] = []

    def render(self, report: FinalReport, layout: ReportLayout, numbered: Numbered,
               images: Mapping[str, bytes]) -> RenderedReport:  # fmt: skip
        self.calls.append(report.model_copy(deep=True))
        if self.fail:
            raise RenderRejected(self.fail)
        if numbered != report_layout.number(report, layout):
            raise RenderRejected("번호 결과가 이 보고서의 것이 아닙니다.")
        texts = [p for _, p in report_layout.paragraphs(report)]
        lines = [line.text for line in numbered.toc]
        lines += [numbered.text(p.text) for p in texts if p.text.strip()]
        lines += [numbered.text(c) for c in numbered.captions.values()]
        needs = sum(1 for p in texts if p.needs and not p.text.strip())
        lost = [
            numbered.inline[b.id]
            for b in report_layout.reading_blocks(report)
            if isinstance(b, FigureBlock) and b.image not in images
        ]
        found = [
            notice("needs_check", needs),
            notice("broken_pointer", len(numbered.broken)),
            notice("figure_missing", len(lost), lost),
        ]
        notices = (*(n for n in found if n.count), notice("logo"))
        return RenderedReport("\n".join(lines).encode(), notices)
