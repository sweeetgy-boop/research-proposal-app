"""공유와 의견 저장 어댑터 (ADR 0103) — 공유 목록과 문서별 의견을 파일로 둔다
(`file_store.FileShareStore`). 문서 본문은 여기 두지 않는다(본문은 과제 폴더 저장소에 그대로)."""

from rra.adapters.shares.file_store import FileShareStore

__all__ = ["FileShareStore"]
