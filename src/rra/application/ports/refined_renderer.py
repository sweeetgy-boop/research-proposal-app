"""다듬은 제안서 → 별지 제2호서식 HWPX 포트 (ADR 0099).

`RefinedProposalRendererPort.render(values)` — 값은 별지 제2호서식 항목 key
(`config/forms/bylaw_annex02.yaml`, `domain/rules/forms.normalize` 모양 — 다듬기의 `final`).
구현은 기존 제안서 렌더러(`adapters/rendering/hwpx.HwpxRenderer`)를 그대로 쓴다: 양식 원본에서 만든
템플릿(`config/templates/proposal_korail.hwpx`)이 있으면 그 칸만 채우고, 없으면 렌더러의 생성 모드.
개인정보·날인·제안일자 칸은 늘 빈칸(값을 받지 않는다). 렌더 실패는 `RenderRejected` 계열.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class RefinedProposalRendererPort(Protocol):
    @property
    def mode(self) -> str:
        """`template`(양식 원본 칸 채우기) | `generate`(양식 원본 없음 — 렌더러가 표를 만든다)."""
        ...

    def render(self, values: Mapping[str, Any]) -> bytes: ...
