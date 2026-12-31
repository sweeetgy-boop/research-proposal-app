"""시사점 후보 찾기와 고르기 (ADR 0152, 월간만). `PeriodicalDesk` 가 부른다."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from rra.application.ports.clock import Stamp
from rra.application.ports.periodical_store import PeriodicalStorePort
from rra.application.ports.periodical_studies import ImplierPort
from rra.application.ports.periodical_writer import Spending
from rra.application.services.periodical_studies import StudyRejected
from rra.domain.models.periodical import Issue
from rra.domain.models.periodical_content import MonthlyContent
from rra.domain.models.periodical_studies import Implied
from rra.domain.rules import periodical_implied as rules

logger = logging.getLogger("rra.periodical")

MONTHLY_ONLY = "시사점은 월간에만 있습니다."
NO_LINES = "사실로 쓸 문장이 모자랍니다. 먼저 글을 써 주십시오."
NOT_YET = "먼저 시사점 후보를 찾아 주십시오."
TOO_FEW = "확인되는 후보가 {n}개뿐입니다. 근거가 모자라면 억지로 채우지 않습니다."


@dataclass(frozen=True)
class ImpliedView:
    """담당자에게 보이는 후보."""

    found: Implied
    picked: tuple[str, ...] = ()
    notes: dict[str, tuple[bool, tuple[str, ...]]] = field(default_factory=dict)


class ImpliedBoard:
    def __init__(self, *, store: PeriodicalStorePort, implier: ImplierPort, clock: Stamp):
        self._store, self._implier, self._clock = store, implier, clock

    def view(self, issue: Issue) -> ImpliedView | None:
        """아직 찾지 않았거나 주간이면 None."""
        found = self._store.work(issue.id).implied
        if found is None or issue.kind != "monthly":
            return None
        picked = tuple(rules.picked(found, issue.content))
        return ImpliedView(found, picked, rules.notes(found, issue.content))

    def ready(self, issue: Issue) -> None:
        if issue.kind != "monthly":
            raise StudyRejected(MONTHLY_ONLY, "kind")
        if len(rules.lines(issue.content)) < rules.FACTS:
            raise StudyRejected(NO_LINES, "no_content")

    async def find(self, issue: Issue, *, spending: Spending) -> tuple[str, list[str]]:
        """(끝났다는 말, 알릴 말). 후보는 호의 옆에 두고 호는 바꾸지 않는다."""
        got = await self._implier.imply(issue, spending=spending)
        work = self._store.work(issue.id)
        done = got.model_copy(update={"at": self._clock()})
        self._store.save_work(issue.id, work.model_copy(update={"implied": done}))
        n = len(got.rows)
        logger.info("periodical.implied issue=%s rows=%d", issue.id, n)
        told = [TOO_FEW.format(n=n)] if n < rules.MOST else []
        return f"시사점 후보 {n}개를 찾았습니다. 두세 개를 골라 주십시오.", told

    def picked(self, issue: Issue, picks: Sequence[str]) -> MonthlyContent:
        """고른 것을 넣은 글. 저장은 부르는 쪽이 한다."""
        found, content = self._store.work(issue.id).implied, issue.content
        if found is None or not isinstance(content, MonthlyContent):
            raise StudyRejected(NOT_YET, "no_implied")
        if why := rules.wrong_picks(found, picks, content):
            raise StudyRejected(why, "picks")
        return rules.with_picks(content, found, picks)

    def first(self, issue: Issue) -> list[str]:
        """규칙의 맨 앞 것 — 사람이 고르지 않는 시험에서만."""
        found = self._store.work(issue.id).implied
        return rules.first_picks(found, issue.content) if found else []


__all__ = ["ImpliedBoard", "ImpliedView"]
