"""서식 렌더 포트 (ADR 0090) — 등록 정보(FormSpec) + 항목 값 → 양식 파일(bytes).

구현은 `adapters/rendering/form_fill.py`: 양식 원본이 있으면 원본의 칸만 채우고, 없으면 항목
정리본을 만든다. 제안서(세칙 별지 제2호서식)는 이 포트가 아니라 `RendererPort`(HwpxRenderer)가
만든다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from rra.application.ports.renderer import RenderRejected
from rra.domain.models.form import FormSpec


class FormFillIncomplete(RenderRejected):
    """값이 있는데 양식 원본에서 그 칸을 찾지 못했다 — 내용이 빠진 문서를 조용히 내보내지 않는다.

    `unfilled` 는 채우지 못한 항목 key. 메시지에는 항목 key 만 넣는다(문서 내용 없음).
    """

    def __init__(self, form_id: str, unfilled: Sequence[str]):
        self.form_id = form_id
        self.unfilled: tuple[str, ...] = tuple(unfilled)
        super().__init__(
            f"{form_id}: 양식 원본에서 칸을 찾지 못한 항목: {', '.join(self.unfilled)}"
        )


@runtime_checkable
class FormRendererPort(Protocol):
    """서식 → HWPX.

    - `render`: 값은 `domain/rules/forms.normalize` 의 모양. 빈 값은 빈칸 그대로 두고, 비워 두는 칸
      (blank)은 어떤 값이 와도 채우지 않는다. 값이 있는 항목의 칸을 원본에서 못 찾으면
      `FormFillIncomplete`.
    - `has_original`: 그 서식의 양식 원본 파일이 있는가 (없으면 항목 정리본으로 나온다).
    - `unfilled`: 원본이 있을 때, 등록 정보의 칸 위치로 찾지 못하는 항목 key (값과 무관한 사전
      점검). 원본이 없거나 정리본으로 내는 서식이면 빈 목록.
    """

    def render(self, spec: FormSpec, values: Mapping[str, Any]) -> bytes: ...

    def has_original(self, spec: FormSpec) -> bool: ...

    def unfilled(self, spec: FormSpec) -> list[str]: ...
