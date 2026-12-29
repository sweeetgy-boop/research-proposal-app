"""한 줄 평가 저장 어댑터 (ADR 0131) — 합계와 "물었다" 표시. 문서·계정 저장소를 읽지 않는다."""

from rra.adapters.ratings.file_store import FileRatingStore
from rra.adapters.ratings.memory import MemoryRatingStore

__all__ = ["FileRatingStore", "MemoryRatingStore"]
