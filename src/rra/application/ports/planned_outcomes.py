"""보고서 화면이 예상 성과 기능에서 읽는 것 (ADR 0124).

기능끼리 서로 import 하지 않는다 — REST 는 요청 때 `ctx.services.get("outcomes")` 를 이 Protocol 로
확인해 쓴다. 기능이 꺼졌으면 서비스가 없다(계획했던 성과 없음·분야 없음). 둘 다 동기·읽기 전용.

- `list_docs(owner, project_id=…)` — 그 과제의 예상 성과(안) 문서, 새 것부터. 잠긴 문서(ADR 0108)와
  읽지 못한 문서는 빠져 있다.
- `project_field(owner, project_id)` — **사용자가 확인한** 과제 분야. 확인 전이면 None(앱의 짐작은
  주지 않는다), 예외 없음.
- `ProjectDocsPort` — 과제 서비스(`ProjectManager`)에서 읽지 못한 문서를 세는 데 쓰는 두 가지.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from rra.application.ports.run_store import RunStorePort
from rra.domain.models.outcomes import OutcomesSettings


@runtime_checkable
class PlannedOutcomesPort(Protocol):
    settings: OutcomesSettings

    def list_docs(self, owner: str, *, project_id: str | None = None) -> list[Any]: ...


@runtime_checkable
class ConfirmedFieldPort(Protocol):
    def project_field(self, owner: str, project_id: str | None) -> str | None: ...


@runtime_checkable
class ProjectDocsPort(Protocol):
    store: RunStorePort

    def get_doc(self, user: str, doc_id: str, version: int | None = None) -> Any: ...
