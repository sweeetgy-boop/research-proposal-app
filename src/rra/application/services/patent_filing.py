"""[특허 출원 완료] 표시 서비스 (ADR 0104 덧붙임 — E1).

    filing = PatentFiling(store, projects, today=…)
    filing.status(owner, project)            → FilingStatus (읽지 못하면 FilingStoreUnreadable)
    filing.set(owner, project, filed=True)   → FilingStatus (켠 날짜 = 오늘, 이미 켜졌으면 그대로)
    filing.patent_filing(owner, project_id)  → (특허 문서 있음, 출원 완료 표시 켜짐) — 예외 없음

판정은 `domain/rules/patent_filing`(과제에 달린 문서 종류·표시가 이 과제의 것인가), 저장은
`PatentFilingStorePort`. 권한은 진입점이 먼저 본다(`ctx.own_project` — 남의 과제 404). 홍보문 같은
다른 기능은 `ctx.services["patents"].patent_filing(owner, project_id)` 로만 읽는다(`PatentDesk` 가
이 서비스로 넘긴다).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from typing import Any

from rra.application.ports.patent_filing_store import FilingStoreUnreadable, PatentFilingStorePort
from rra.domain.models.patent_filing import FilingStatus
from rra.domain.models.project import Project
from rra.domain.rules import patent_filing as rules

logger = logging.getLogger("rra.patents")


class PatentFiling:
    def __init__(
        self,
        store: PatentFilingStorePort,
        projects: Any,  # ProjectManager (동기 메서드)
        *,
        today: Callable[[], date] = date.today,
    ) -> None:
        self.store = store
        self.projects = projects
        self.today = today

    def status(self, owner: str, project: Project) -> FilingStatus:
        mark = self.store.get(owner, project.id)
        return rules.status(project.kinds(), mark, project.id, project.created_at)

    def set(self, owner: str, project: Project, *, filed: bool) -> FilingStatus:
        """켜기·끄기. 켤 때 이미 이 과제의 표시가 있으면 날짜를 바꾸지 않는다(같은 요청을 두 번
        보내도 같은 결과). 다른 과제의 옛 표시(지운 뒤 같은 id 로 다시 생긴 과제)는 새 표시로
        바꾼다."""
        mark = self.store.get(owner, project.id)
        if filed:
            if not rules.mark_applies(mark, project.id, project.created_at):
                self.store.put(owner, rules.new_mark(project.id, project.created_at, self.today()))
        elif mark is not None:
            self.store.delete(owner, project.id)
        return self.status(owner, project)

    def field(self, owner: str, project: Project) -> dict[str, Any]:
        """과제 응답 칸 `patents` — `{filed, filed_on}`. 읽지 못하면 예외(그 칸만 빠진다)."""
        now = self.status(owner, project)
        return {
            "filed": now.filed,
            "filed_on": now.filed_on.isoformat() if now.filed_on else None,
        }

    def patent_filing(self, owner: str, project_id: str) -> tuple[bool, bool]:
        """(과제에 특허 문서가 있음, 출원 완료 표시가 있음) — 동기, 예외를 내지 않는다. 과제를 읽지
        못하면 (False, False), 과제는 읽었는데 표시를 읽지 못하면 (문서 있음, False) — 주의를
        띄우는 쪽으로 기운다."""
        if not owner or not project_id or self.projects is None:
            return False, False
        try:
            project = self.projects.get_project(owner, project_id)
        except Exception as exc:  # noqa: BLE001 — 다른 기능의 화면을 막지 않는다
            logger.warning("patents.filing_project_failed error=%s", type(exc).__name__)
            return False, False
        kinds = project.kinds()
        try:
            mark = self.store.get(owner, project.id)
        except FilingStoreUnreadable:
            return rules.has_patent_docs(kinds), False
        except Exception as exc:  # noqa: BLE001
            logger.warning("patents.filing_read_failed error=%s", type(exc).__name__)
            return rules.has_patent_docs(kinds), False
        return rules.filing_state(kinds, mark, project.id, project.created_at)
