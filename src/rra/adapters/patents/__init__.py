"""특허 기능 저장 어댑터 (ADR 0104 덧붙임 — E1) — [특허 출원 완료] 표시를 파일로 둔다
(`filing_store.FilePatentFilingStore`). 특허 문서 본문은 여기 두지 않는다(본문은 과제 폴더
저장소)."""

from rra.adapters.patents.filing_store import FilePatentFilingStore

__all__ = ["FilePatentFilingStore"]
