"""연구과제 홍보문 한글 파일 포트 (ADR 0106 덧붙임) — 정리본 글(`PromoFile`) → HWPX(bytes).

구현은 `adapters/rendering/promo_hwpx.py`(python-hwpx). 무엇을 쓸지는 모두 도메인이 정한다
(`domain/rules/promo.promo_file` — 첫 줄 "홍보 단계: …", 초안 안내, 출처, 갈래별 칸·표). 어댑터는
그 순서대로 그리기만 한다. 글은 XML 금지 문자를 지우고 노드로 넣는다(보안 F).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.promo import PromoFile

HWPX_MEDIA_TYPE = "application/hwp+zip"


@runtime_checkable
class PromoRendererPort(Protocol):
    def render(self, doc: PromoFile) -> bytes: ...
