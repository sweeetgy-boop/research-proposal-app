"""과제 분야(경영/기술) 확인값 서비스 (ADR 0122).

    fields = OutcomeFields(store, project_store=…, today=…, clock=…)
    fields.get(owner, project)                 → FieldMark | None (읽지 못하면 FieldStoreUnreadable)
    fields.set(owner, project, "technology")   → FieldMark | None (None 이면 지운다)
    fields.project_field(owner, project_id)    → "management" | "technology" | None — 예외 없음

권한은 진입점이 먼저 본다(`ctx.own_project` — 남의 과제 404). 과제를 지울 때 부르는 훅이 틀에
없으므로, 지운 과제의 확인값은 그 소유자의 과제 응답·저장 때 치운다(`sweep` — 소유자마다
`SWEEP_SECONDS` 에 한 번). 그 전에도 옛 값이 새 과제에 붙지는 않는다(만든 시각을 견준다).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from rra.application.ports.outcome_field_store import OutcomeFieldStorePort
from rra.application.ports.run_store import ProjectNotFound
from rra.domain.models.project import Project
from rra.domain.models.research_field import FIELD_LABELS, FieldMark, ResearchField
from rra.domain.rules.research_field import mark_applies

logger = logging.getLogger("rra.outcomes")

SWEEP_SECONDS = 3600.0


class OutcomeFields:
    def __init__(
        self,
        store: OutcomeFieldStorePort,
        *,
        project_store: Any,  # RunStorePort — `load_project`·`project_ids`
        today: Callable[[], date] = date.today,
        clock: Callable[[], float] = time.monotonic,
        sweep_seconds: float = SWEEP_SECONDS,
    ) -> None:
        self.store = store
        self.project_store = project_store
        self.today = today
        self.clock = clock
        self.sweep_seconds = sweep_seconds
        self._swept: dict[str, float] = {}

    def get(self, owner: str, project: Project) -> FieldMark | None:
        mark = self.store.get(owner, project.id)
        return mark if mark_applies(mark, project.id, project.created_at) else None

    def set(self, owner: str, project: Project, field: ResearchField | None) -> FieldMark | None:
        self.sweep(owner, force=True)
        if field is None:
            self.store.delete(owner, project.id)
            return None
        now = self.get(owner, project)
        if now is not None and now.field == field:
            return now  # 같은 값을 다시 보내도 확인한 날은 그대로
        mark = FieldMark(
            project_id=project.id,
            project_created_at=project.created_at or "",
            field=field,
            confirmed_on=self.today(),
        )
        self.store.put(owner, mark)
        return mark

    def response_field(self, owner: str, project: Project) -> dict[str, Any]:
        """과제 응답 칸 `outcomes` — `{field, field_label}`(확인 전이면 둘 다 None)."""
        self.sweep(owner)
        mark = self.get(owner, project)
        field = mark.field if mark else None
        return {"field": field, "field_label": FIELD_LABELS.get(field or "")}

    def project_field(self, owner: str, project_id: str | None) -> ResearchField | None:
        if not owner or not project_id:
            return None
        try:
            mark = self.get(owner, self.project_store.load_project(owner, project_id))
        except (ProjectNotFound, ValueError):
            return None
        except Exception as exc:  # noqa: BLE001 — 다른 기능의 화면을 막지 않는다
            logger.warning("outcomes.field_read_failed error=%s", type(exc).__name__)
            return None
        return mark.field if mark else None

    def sweep(self, owner: str, *, force: bool = False) -> int:
        """지운 과제의 확인값을 치운다 → 지운 수. 실패해도 조용히 넘어간다(다음에 다시)."""
        now = self.clock()
        last = self._swept.get(owner)
        if not force and last is not None and now - last < self.sweep_seconds:
            return 0
        self._swept[owner] = now
        try:
            ids = set(self.project_store.project_ids(owner))
            # 과제가 하나도 안 보이면 저장소를 잘못 읽은 것일 수 있다 — 지우지 않는다
            return self.store.prune(owner, ids) if ids else 0
        except Exception as exc:  # noqa: BLE001
            logger.warning("outcomes.field_sweep_failed error=%s", type(exc).__name__)
            return 0
