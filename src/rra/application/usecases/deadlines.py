"""기한 관리 (ADR 0096) — 과제의 규정 기한 표, 내 과제 전체의 다가오는 기한, 하루 한 번의 기한 알림.

계산은 전부 `domain/rules/research_deadlines`(순수 함수)가 한다. 여기는 과제를 읽어 그 함수에 넘기고
알림 포트로 알리는 흐름만 둔다. AI 호출·검색·네트워크는 없다.

- `table(project)`: 과제 하나의 기한 표(지난 기한 포함)와 날짜가 모자랄 때의 안내.
- `source(project, today)`: 과제 응답의 기한 목록에 합칠 모양(`ctx.add_deadline_source`).
- `board(owners, today)`: 그 소유자들의 끝나지 않은 과제에서 다가오는 기한(날짜순)과, 날짜가 없어
  기한을 셈하지 못한 과제.
- `send_notices(today)`: 모든 과제를 훑어 오늘이 알림 시점인 기한마다 과제 소유자에게 알린다.
  같은 날 같은 기한은 한 번만(보낸 기록 `DeadlineNoticeLogPort`), 끝난(완료·보관) 과제는 건너뛴다.
  과제 하나·알림 하나의 오류가 나머지를 막지 않고, 일 전체를 실패시키지 않는다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from rra.application.ports.deadline_notices import DeadlineNoticeLogPort
from rra.application.ports.notifier import NotifierPort
from rra.domain.models.notification import Notification
from rra.domain.models.project import Deadline, Project, ProjectStage
from rra.domain.models.research_deadline import DeadlineSettings, ResearchDeadline
from rra.domain.rules import research_deadlines as rules
from rra.domain.rules.project_stage import stage_of

logger = logging.getLogger("rra.deadlines")

MAX_BOARD_ROWS = 500
DELIVERED = frozenset({"sent", "queued"})


class ProjectCatalog(Protocol):
    """과제를 읽는 쪽 — `ProjectManager` 의 기존 메서드만 쓴다."""

    def owners(self) -> list[str]: ...

    def list_projects(self, user: str, *, adopt: bool = True) -> list[Project]: ...


@dataclass(frozen=True)
class DeadlineTable:
    """과제 하나의 기한 표. `hint` 는 날짜가 모자라 셈하지 못한 기한이 있을 때의 안내
    (없으면 빈칸)."""

    project: Project
    deadlines: list[ResearchDeadline]
    hint: str = ""


@dataclass(frozen=True)
class BoardRow:
    project: Project
    deadline: ResearchDeadline
    days_left: int


@dataclass(frozen=True)
class DeadlineBoard:
    rows: list[BoardRow] = field(default_factory=list)
    undated: list[Project] = field(default_factory=list)  # 날짜가 모자라 기한을 다 셈하지 못한 과제
    truncated: bool = False


@dataclass
class NoticeReport:
    """하루 일 한 번의 결과 — 건수만(제목·이름 없음)."""

    projects: int = 0  # 살펴본 과제
    sent: int = 0
    already: int = 0  # 오늘 이미 보낸 것(다시 돌렸을 때)
    failed: int = 0  # 알림이 어느 갈래로도 나가지 못했다
    errors: int = 0  # 읽지 못한 소유자·과제


def active(project: Project, today: date) -> bool:
    """끝나지 않은 과제인가 — 보관한 과제와 완료(완료예정일이 지남) 과제는 기한을 알리지 않는다."""
    return not project.archived and stage_of(project, today) is not ProjectStage.DONE


class Deadlines:
    def __init__(
        self,
        projects: ProjectCatalog,
        notifier: NotifierPort,
        log: DeadlineNoticeLogPort,
        settings: DeadlineSettings | None = None,
    ) -> None:
        self.projects = projects
        self.notifier = notifier
        self.log = log
        self.settings = settings or DeadlineSettings()

    # ── 계산(순수 함수 부르기) ─────────────────────────────
    @staticmethod
    def of(project: Project) -> list[ResearchDeadline]:
        return rules.research_deadlines(project.started_on, project.due_on)

    def table(self, project: Project) -> DeadlineTable:
        return DeadlineTable(
            project=project,
            deadlines=self.of(project),
            hint=rules.hint(project.started_on, project.due_on),
        )

    def source(self, project: Project, today: date) -> list[Deadline]:
        """과제 응답의 기한 목록에 합칠 기한 (`ctx.add_deadline_source("deadlines", …)`)."""
        return [d.to_project_deadline() for d in self.of(project)]

    def board(
        self, owners: Iterable[str], today: date, *, limit: int = MAX_BOARD_ROWS
    ) -> DeadlineBoard:
        """그 소유자들의 끝나지 않은 과제에서 다가오는 기한 — 날짜순(같은 날은 과제·key 순)."""
        rows: list[BoardRow] = []
        undated: list[Project] = []
        for owner in owners:
            for project in self.projects.list_projects(owner, adopt=False):
                if not active(project, today):
                    continue
                table = self.table(project)
                if table.hint:
                    undated.append(project)
                rows.extend(
                    BoardRow(project, d, rules.days_left(d, today))
                    for d in rules.upcoming(table.deadlines, today)
                )
        rows.sort(key=lambda r: (r.deadline.date, r.project.id, r.deadline.key))
        cut = max(1, min(int(limit), MAX_BOARD_ROWS))
        return DeadlineBoard(rows=rows[:cut], undated=undated, truncated=len(rows) > cut)

    # ── 하루 한 번: 기한 알림 ──────────────────────────────
    def _already(self, today: date, user: str, project_id: str, key: str) -> bool:
        try:
            return bool(self.log.sent(today, user, project_id, key))
        except Exception as exc:  # noqa: BLE001 — 기록을 못 읽으면 보낸다(빠지는 것보다 낫다)
            logger.warning("deadlines.notice.log_failed op=read error=%s", type(exc).__name__)
            return False

    def _record(self, today: date, user: str, project_id: str, key: str) -> None:
        try:
            self.log.record(today, user, project_id, key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("deadlines.notice.log_failed op=write error=%s", type(exc).__name__)

    async def _notify(
        self, user: str, project: Project, deadline: ResearchDeadline, left: int
    ) -> bool:
        """알림 하나 — 어느 갈래로든 나갔으면 True. 알림 포트는 예외를 내지 않지만 한 번 더
        막는다."""
        try:
            deliveries: Sequence[Any] = await self.notifier.notify(
                Notification(
                    audience="user",
                    user=user,
                    kind="deadline",
                    title=rules.notice_title(deadline, left, project.title),
                    link=f"/projects/{project.id}",
                )
            )
        except Exception as exc:  # noqa: BLE001 — 알림 실패가 하루 일을 실패시키지 않는다
            logger.warning("deadlines.notice.notify_failed error=%s", type(exc).__name__)
            return False
        return any(getattr(d, "status", "") in DELIVERED for d in deliveries or ())

    async def _notify_project(
        self, project: Project, owner: str, today: date, report: NoticeReport
    ) -> None:
        if not active(project, today):
            return
        report.projects += 1
        user = project.user or owner
        days = self.settings.notice_days_before
        for deadline, left in rules.notices_due(self.of(project), today, days):
            if self._already(today, user, project.id, deadline.key):
                report.already += 1
            elif await self._notify(user, project, deadline, left):
                self._record(today, user, project.id, deadline.key)
                report.sent += 1
            else:
                report.failed += 1

    async def send_notices(self, today: date) -> NoticeReport:
        """오늘이 알림 시점인 기한을 과제 소유자에게 알린다. 예외를 밖으로 내지 않는다(과제 목록을
        아예 읽지 못한 경우만 빼고 — 그때는 하루 일이 실패로 기록된다)."""
        report = NoticeReport()
        for owner in self.projects.owners():
            try:
                found = self.projects.list_projects(owner, adopt=False)
            except Exception as exc:  # noqa: BLE001 — 한 사람의 과제를 못 읽어도 나머지는 알린다
                report.errors += 1
                logger.warning("deadlines.notice.owner_failed error=%s", type(exc).__name__)
                continue
            for project in found:
                try:
                    await self._notify_project(project, owner, today, report)
                except Exception as exc:  # noqa: BLE001 — 과제 하나의 오류가 나머지를 막지 않는다
                    report.errors += 1
                    logger.warning("deadlines.notice.project_failed error=%s", type(exc).__name__)
        logger.info(
            "deadlines.notice.done projects=%d sent=%d already=%d failed=%d errors=%d",
            report.projects,
            report.sent,
            report.already,
            report.failed,
            report.errors,
        )
        return report
