"""발표자료 파일 포트 (ADR 0105) — 슬라이드 목록(`DeckText`) → PPTX(bytes).

구현은 `adapters/rendering/slides_pptx.py`(python-pptx). 무엇을 쓸지는 모두 도메인이 정한다
(`domain/rules/slides.deck_text` — 표지·안내 문구·글머리·자리 표시·표·발표자 노트). 어댑터는
그리기만 한다: 표준 꼴(제목 + 글머리 목록 + 표), 발표자 이름·부서 칸은 빈칸, 그림 없음.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.application.ports.renderer import RenderRejected
from rra.domain.models.slides import DeckText

PPTX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


class SlidesRenderFailed(RenderRejected):
    """파일을 만들지 못했다 — 메시지에 문서 내용을 넣지 않는다."""


class SlidesRendererUnavailable(SlidesRenderFailed):
    """파일 기능 자체가 준비되지 않았다(설치 묶음에 라이브러리가 없다) — 다시 시도해도 안 된다.
    REST 는 503 + 관리자에게 알리라는 문구(`SlidesRenderFailed` 의 409 "잠시 뒤 다시"와 다르다)."""


@runtime_checkable
class SlidesRendererPort(Protocol):
    def render(self, deck: DeckText) -> bytes: ...
