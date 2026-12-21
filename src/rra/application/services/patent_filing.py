"""[특허 출원 완료] 표시 서비스 (ADR 0104 덧붙임 — E1).

    filing = PatentFiling(store, projects, project_store=…, today=…)
    filing.status(owner, project)            → FilingStatus (읽지 못하면 FilingStoreUnreadable)
    filing.set(owner, project, filed=True)   → FilingStatus (켠 날짜 = 오늘, 이미 켜졌으면 그대로)
    filing.patent_filing(owner, project_id)  → (특허 문서 있음, 출원 완료 표시 켜짐) — 예외 없음

원칙: **읽지 못하면 홍보문 주의를 띄우는 쪽으로.** 특허 문서 유무는 정리된 과제(`get_project`
— 읽지 못한 문서의 연결은 버린다)의 종류와 **저장된(정리 전) 과제 파일의 연결 종류**를 합쳐 본다
— 특허 문서 파일이 깨져도 연결은 남아 있으므로 "문서 있음"이 사라지지 않는다(지운 문서는
`delete_doc` 이 연결을 끊으므로 남지 않는다).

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
from rra.application.ports.run_store import ProjectNotFound, ProjectUnreadable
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
        project_store: Any = None,  # RunStorePort — 저장된(정리 전) 과제 파일의 연결 종류를 읽는다
        today: Callable[[], date] = date.today,
    ) -> None:
        self.store = store
        self.projects = projects
        self.project_store = project_store
        self.today = today

    def _stored_kinds(self, owner: str, project_id: str) -> set[str]:
        """저장된 과제 파일의 연결 종류 — 정리 전 값(못 읽은 문서의 연결도 남아 있다). 저장소가
        없으면 빈 집합. 읽기 오류는 그대로 낸다(부르는 쪽이 정한다)."""
        if self.project_store is None:
            return set()
        return {d.kind for d in self.project_store.load_project(owner, project_id).documents}

    def _kinds(self, owner: str, project: Project) -> set[str]:
        """화면·REST 용 — 정리된 종류 + 저장된 연결 종류(못 읽으면 정리된 종류만)."""
        kinds = set(project.kinds())
        try:
            kinds |= self._stored_kinds(owner, project.id)
        except Exception as exc:  # noqa: BLE001 — 화면은 정리된 값으로라도 연다
            logger.warning("patents.filing_links_failed error=%s", type(exc).__name__)
        return kinds

    def status(self, owner: str, project: Project) -> FilingStatus:
        mark = self.store.get(owner, project.id)
        return rules.status(self._kinds(owner, project), mark, project.id, project.created_at)

    def set(self, owner: str, project: Project, *, filed: bool) -> FilingStatus:
        """켜기·끄기. 켤 때 이미 이 과제의 표시가 있으면 날짜를 바꾸지 않는다(같은 요청을 두 번
        보내도 같은 결과). 만든 시각이 다른 옛 표시(지운 뒤 같은 id 로 새로 만든 과제)는 새 표시로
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
        """(과제에 특허 문서가 있음, 출원 완료 표시가 있음) — 동기, 예외를 내지 않는다.

        - 없는 과제·남의 과제·꼴이 아닌 키: (False, False).
        - **읽지 못하면 출원 전으로 보고 주의를 띄운다** — 과제 파일·연결·표시 파일 가운데 하나라도
          읽지 못하면 (True, False)(`rules.UNREADABLE_STATE`). 표시만 켜 두고 문서가 없던 과제도
          표시 파일이 깨지면 주의가 뜬다(조용히 안내도 주의도 없어지지 않게).
        """
        if not owner or not project_id or self.projects is None:
            return False, False
        try:
            project = self.projects.get_project(owner, project_id)
            kinds = set(project.kinds()) | self._stored_kinds(owner, project_id)
        except ProjectUnreadable:
            logger.warning("patents.filing_project_unreadable")
            return rules.UNREADABLE_STATE
        except (ProjectNotFound, ValueError):  # 없는 과제·남의 과제·꼴이 아닌 키
            return False, False
        except Exception as exc:  # noqa: BLE001 — 다른 기능의 화면을 막지 않는다
            logger.warning("patents.filing_project_failed error=%s", type(exc).__name__)
            return rules.UNREADABLE_STATE
        try:
            mark = self.store.get(owner, project.id)
        except FilingStoreUnreadable:
            return rules.UNREADABLE_STATE
        except Exception as exc:  # noqa: BLE001
            logger.warning("patents.filing_read_failed error=%s", type(exc).__name__)
            return rules.UNREADABLE_STATE
        return rules.filing_state(kinds, mark, project.id, project.created_at)
