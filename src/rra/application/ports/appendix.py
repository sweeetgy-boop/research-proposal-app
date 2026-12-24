"""별첨 포트 (ADR 0116) — 제안서 한글 파일 끝에 붙는 표의 원천과 붙이는 쪽.

- `AppendixSource`: 기능이 구현한다. 그 제안서에 붙일 별첨을 돌려준다(없으면 빈 목록). 조립 확장이
  `parts.runs.add_appendix_source("<기능>", source, label="<화면 이름>")` 로 건다 — 기능이 꺼져
  있으면 걸리지 않는다. 예외를 내지 않는 것이 원칙이지만, 내더라도 RunManager 는 그 원천만 빼고
  제안서를 내보낸다(알림 한 줄).
- `AppendixRendererPort`: 어댑터(`adapters/rendering/hwpx_appendix.HwpxAppendix`)가 구현한다.
  렌더가 끝난 제안서 바이트 뒤에 별첨을 붙인 새 바이트를 돌려준다. 붙일 수 없으면 `RenderRejected`
  하위 예외 — RunManager 가 별첨 없이 내보낸다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from rra.domain.models.appendix import Appendix


@runtime_checkable
class AppendixSource(Protocol):
    async def appendices(self, user: str, run_id: str) -> list[Appendix]:
        """그 사용자의 그 제안서에 붙일 별첨들(문서에 나올 순서). 붙일 것이 없으면 빈 목록."""
        ...


@runtime_checkable
class AppendixRendererPort(Protocol):
    def attach(self, data: bytes, appendices: Sequence[Appendix]) -> bytes:
        """제안서 HWPX 바이트 끝에 별첨을 새 쪽으로 붙인다. 별첨이 없으면 받은 바이트 그대로."""
        ...
