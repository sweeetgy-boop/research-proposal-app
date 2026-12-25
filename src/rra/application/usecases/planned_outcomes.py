"""보고서 화면에 줄 "계획했던 성과"와 확인한 분야 (ADR 0124) — 읽기만, 저장·AI·검색 없음.

`service` 는 예상 성과 기능의 서비스(`ctx.services.get("outcomes")`) — 기능이 꺼졌으면 None.
권한은 진입점이 먼저 본다(과제 주인·관리자만).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from rra.application.ports import (
    DocNotFound,
    DocUnreadable,
    ProjectNotFound,
    ProjectUnreadable,
)
from rra.application.ports.planned_outcomes import (
    ConfirmedFieldPort,
    PlannedOutcomesPort,
    ProjectDocsPort,
)
from rra.application.services.project_manager import DocLocked
from rra.domain.models.outcomes import OutcomesContent
from rra.domain.rules.planned_outcomes import PlannedGroup, lost_choice, planned_outcomes

OUTCOMES_KIND = "expected_outcomes"


@dataclass(frozen=True)
class PlannedView:
    groups: list[PlannedGroup] = field(default_factory=list)
    unreadable: int = 0  # 읽지 못해 빠진 예상 성과(안) 문서 수(잠긴 문서는 세지 않는다)


def planned_for_project(
    service: object, projects: ProjectDocsPort, owner: str, project_id: str
) -> PlannedView:
    """그 과제의 모든 예상 성과(안) 문서에서 고른 것 — 새 문서부터 합친다. 파일이 깨졌거나 내용의
    꼴이 맞지 않거나 고른 후보를 찾지 못한 문서는 `unreadable` 로 센다."""
    if not isinstance(service, PlannedOutcomesPort):
        return PlannedView()
    docs = service.list_docs(owner, project_id=project_id)
    unreadable = _broken_files(projects, owner, project_id, {d.id for d in docs})
    contents = []
    for doc in docs:
        try:
            content = OutcomesContent.model_validate(dict(doc.content or {}))
        except ValueError:
            unreadable += 1
            continue
        unreadable += lost_choice(content)
        contents.append(content)
    return PlannedView(planned_outcomes(contents, service.settings.kinds), unreadable)


def _broken_files(projects: ProjectDocsPort, owner: str, project_id: str, seen: set[str]) -> int:
    """저장된 과제 파일에는 연결돼 있는데 읽지 못하는 문서 수 — 목록과 과제 응답에서는 빠진다."""
    try:
        links = projects.store.load_project(owner, project_id).documents
    except (ProjectNotFound, ProjectUnreadable):
        return 0  # 진입점이 과제를 막 읽었다 — 그 사이에 지워진 경우뿐
    count = 0
    for link in links:
        if link.kind != OUTCOMES_KIND or link.doc_id in seen:
            continue
        try:
            projects.get_doc(owner, link.doc_id)
        except (DocLocked, DocNotFound):
            continue  # 잠긴 문서는 화면이 과제 응답에서 센다
        except DocUnreadable:
            count += 1
    return count


def confirmed_field(service: object, owner: str, project_id: str | None) -> str | None:
    """사용자가 확인한 과제 분야 — 없으면 None. 짐작한 값은 오지 않는다."""
    if not project_id or not isinstance(service, ConfirmedFieldPort):
        return None
    return service.project_field(owner, project_id)
