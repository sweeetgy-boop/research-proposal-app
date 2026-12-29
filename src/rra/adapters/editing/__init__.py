"""편집 화면이 다루는 문서 (ADR 0132) — `EditableDocPort`·`EditMemoPort` 의 구현과 가짜.

- `ProposalEditor` 제안서, `FormDocEditor` 작업 문서(칸 표 `rules/edit_tables` 대로).
- `ProposalGrounds` 제안서 문단이 인용한 자료의 글 (AI 고치기, ADR 0134).
- `WorkDocGrounds` 작업 문서에 적혀 있는 문단의 근거 (ADR 0136).
- `FileEditMemo`·`InMemoryEditMemo` 자동 저장 기록, `InMemoryEditableDoc` 시험용 문서.

저장소를 직접 쓰지 않는다 — 조립이 넘겨 준 관리자(RunManager·ProjectManager)의 기존 저장 길만
부른다. 관리자의 예외 종류도 조립이 넘긴다(어댑터는 application 의 서비스를 import 하지 않는다).
"""

from .form_doc import FormDocEditor
from .grounds import ProposalGrounds, WorkDocGrounds
from .memo import FileEditMemo, InMemoryEditMemo
from .memory import InMemoryEditableDoc
from .proposal import ProposalEditor, SaveErrors

__all__ = [
    "FileEditMemo",
    "FormDocEditor",
    "InMemoryEditMemo",
    "InMemoryEditableDoc",
    "ProposalEditor",
    "ProposalGrounds",
    "SaveErrors",
    "WorkDocGrounds",
]
