"""공유 문서 화면의 머리 안내 가운데 **지금 상태로** 정해지는 것 (ADR 0127).

저장된 글만으로 정해지는 안내는 `domain/rules/share_items` 가 만든다. 다른 기능의 상태가 필요한
것(홍보문의 특허 출원 전 주의)만 이 포트로 받는다 — 공유 기능은 그 기능의 usecase 를 모른다.
`services` 는 요청 때의 서비스 표(꺼진 기능은 없다). 예외가 나면 화면은 본문 없이 열린다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from rra.domain.models.project import WorkDoc


@runtime_checkable
class ShareNoticePort(Protocol):
    def lines(self, doc: WorkDoc, services: Mapping[str, Any]) -> Sequence[str]: ...
