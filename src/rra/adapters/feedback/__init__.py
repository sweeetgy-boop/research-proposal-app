"""오류·건의 저장 어댑터 (ADR 0098) — 접수 기록을 파일로 둔다(`file_store.FileFeedbackStore`).

이 패키지는 문서·제안서 저장소와 AI·문서 출력 어댑터를 import 하지 않는다 — 접수 기록에 제안서
내용이 들어갈 길이 없다(계약 조각은 ADR 0098 "메인에 넘길 변경").
"""

from rra.adapters.feedback.file_store import FileFeedbackStore

__all__ = ["FileFeedbackStore"]
