"""한글 파일 만들기가 아직 없을 때 (ADR 0138 이 병합되기 전)."""

from __future__ import annotations

from rra.application.ports.renderer import RenderRejected


class NoReportRenderer:
    def render(self, report, layout, numbered, images):
        raise RenderRejected("not_ready")
