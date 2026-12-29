"""한 줄 평가 저장 포트 (ADR 0131) — 합계와 "물었다" 표시만. 답 한 건을 저장하는 메서드는 없다.

구현은 파일(`adapters/ratings/file_store.py`, `data/ratings/` 700/600)과 메모리
(`adapters/ratings/memory.py` — 가짜 모드·시험). 둘은 같은 포트 계약 시험을 지난다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.rating import RatingAnswer, RatingTotals


class RatingStoreUnavailable(RuntimeError):
    """합계·표시 파일을 읽거나 쓸 수 없다(깨진 파일·디스크 오류). 깨진 파일은 덮어쓰지 않는다 —
    빈 값으로 보면 합계가 사라지고 이미 물은 문서에 또 묻는다."""


@runtime_checkable
class RatingStorePort(Protocol):
    def claim(self, mark: str) -> bool:
        """처음 묻는 문서면 "물었다"고 적고 True, 이미 물었으면 False (한 번에 하나만 True)."""
        ...

    def close(self, mark: str) -> bool:
        """물은 문서의 답(또는 건너뜀)을 처음 받으면 True. 묻지 않았거나 이미 받았으면 False."""
        ...

    def add(self, kind: str, answer: RatingAnswer, *, batch: int) -> None:
        """그 종류의 합계에 더한다. 보이는 합계는 `batch` 건이 모일 때만 바뀐다(규칙은 domain)."""
        ...

    def totals(self) -> RatingTotals: ...


@runtime_checkable
class RatingSecretPort(Protocol):
    def secret(self) -> bytes:
        """지문을 만드는 서버 비밀(없으면 만든다). 쓸 수 없으면 RatingStoreUnavailable."""
        ...
