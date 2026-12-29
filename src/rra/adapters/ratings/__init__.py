"""한 줄 평가 저장 어댑터 (ADR 0131) — 합계와 "물었다" 표시, 지문 비밀. 문서·계정 저장소를 읽지
않는다."""

from rra.adapters.ratings.file_store import FileRatingStore
from rra.adapters.ratings.key_file import FileRatingKey
from rra.adapters.ratings.memory import MemoryRatingKey, MemoryRatingStore

__all__ = ["FileRatingKey", "FileRatingStore", "MemoryRatingKey", "MemoryRatingStore"]
