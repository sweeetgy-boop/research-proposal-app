"""보고서 화면에 줄 "계획했던 성과"와 확인한 분야 (ADR 0124) — 읽기만, 저장·AI·검색 없음.

`service` 는 예상 성과 기능의 서비스(`ctx.services.get("outcomes")`) — 기능이 꺼졌으면 None.
권한은 진입점이 먼저 본다(과제 주인·관리자만).
"""

from __future__ import annotations

from rra.application.ports.planned_outcomes import ConfirmedFieldPort, PlannedOutcomesPort
from rra.domain.rules.outcomes import read_content
from rra.domain.rules.planned_outcomes import PlannedGroup, planned_outcomes


def planned_for_project(service: object, owner: str, project_id: str) -> list[PlannedGroup]:
    """그 과제의 모든 예상 성과(안) 문서에서 고른 것 — 새 문서부터 합친다."""
    if not isinstance(service, PlannedOutcomesPort):
        return []
    docs = service.list_docs(owner, project_id=project_id)
    return planned_outcomes((read_content(d.content) for d in docs), service.settings.kinds)


def confirmed_field(service: object, owner: str, project_id: str | None) -> str | None:
    """사용자가 확인한 과제 분야 — 없으면 None. 짐작한 값은 오지 않는다."""
    if not project_id or not isinstance(service, ConfirmedFieldPort):
        return None
    return service.project_field(owner, project_id)
