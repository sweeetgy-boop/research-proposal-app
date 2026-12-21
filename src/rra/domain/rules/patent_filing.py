"""[특허 출원 완료] 표시 판정 (ADR 0104 덧붙임 — E1). 순수 함수만.

- `has_patent_docs(kinds)` — 과제에 선행기술 조사서·직무발명 신고서 초안·명세서 초안 가운데 하나라도
  있는가(과제에 달린 문서 종류로 본다).
- `mark_applies(mark, project_id, created_at)` — 저장된 표시가 **이** 과제의 것인가. 과제 id 가
  같아도 만든 시각이 다르면(지운 뒤 다시 생긴 과제) 옛 표시는 붙지 않는다.
- `filing_state(kinds, mark, project_id, created_at)` — (특허 문서 있음, 출원 완료 표시 켜짐).
- `status(...)` — 화면·REST 의 모양(`FilingStatus`).
"""

from __future__ import annotations

from collections.abc import Iterable

from rra.domain.models.patent_filing import FilingMark, FilingStatus
from rra.domain.models.patents import DOC_KINDS as PATENT_DOC_KINDS


def has_patent_docs(kinds: Iterable[str]) -> bool:
    return any(k in PATENT_DOC_KINDS for k in kinds)


def mark_applies(mark: FilingMark | None, project_id: str, created_at: str) -> bool:
    if mark is None:
        return False
    return mark.project_id == project_id and (mark.project_created_at or "") == (created_at or "")


def filing_state(
    kinds: Iterable[str], mark: FilingMark | None, project_id: str, created_at: str
) -> tuple[bool, bool]:
    return has_patent_docs(kinds), mark_applies(mark, project_id, created_at)


def status(
    kinds: Iterable[str], mark: FilingMark | None, project_id: str, created_at: str
) -> FilingStatus:
    has_docs, filed = filing_state(kinds, mark, project_id, created_at)
    return FilingStatus(
        has_patent_docs=has_docs,
        filed=filed,
        filed_on=mark.filed_on if filed and mark is not None else None,
    )


def new_mark(project_id: str, created_at: str, today) -> FilingMark:
    """켤 때 저장할 표시 — 켠 날짜와 과제의 만든 시각만."""
    return FilingMark(project_id=project_id, project_created_at=created_at or "", filed_on=today)
