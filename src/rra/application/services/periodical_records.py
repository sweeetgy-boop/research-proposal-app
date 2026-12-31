"""정기 보고서의 곁기록을 적고 읽는다 (ADR 0153) — 돈을 낸 일과 AI 가 쓴 글.

적지 못해도 하던 일을 멈추지 않는다. 돈은 이미 나갔고 글은 저장됐다.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

from rra.application.ports.clock import Stamp
from rra.application.ports.periodical_records import PeriodicalRecordsPort
from rra.application.ports.periodical_store import PeriodicalUnreadable
from rra.domain.models.periodical import Issue, PeriodicalJob
from rra.domain.models.periodical_records import Payment, StepRun, Trail
from rra.domain.rules import periodical_costs as costs
from rra.domain.rules import periodical_trail as trails

logger = logging.getLogger("rra.periodical")


class PeriodicalRecords:
    def __init__(self, book: PeriodicalRecordsPort, clock: Stamp):
        self._book, self._clock = book, clock

    # ── 비용 ─────────────────────────────────────────────
    def pay(self, issue_id: str, kind: str, usd: float | None) -> None:
        """AI 의 답을 하나 받을 때마다 — 일이 멈추거나 앱이 꺼져도 그때까지 쓴 돈이 남는다."""
        row = Payment(
            at=self._clock(),
            issue=issue_id,
            kind=kind,
            usd=round(usd or 0, 8),
            unpriced=1 if usd is None else 0,
        )
        try:
            self._book.pay(row)
        except PeriodicalUnreadable:
            logger.error("periodical.payment_lost issue=%s step=%s", issue_id, kind)

    def payer(self, issue_id: str, kind: str) -> Callable[[float | None], None]:
        return lambda usd: self.pay(issue_id, kind, usd)

    def payments(self) -> tuple[list[Payment], int]:
        return self._book.payments()

    def cost(self, issue: Issue) -> costs.IssueCost:
        try:
            rows = self._book.payments()[0]
        except PeriodicalUnreadable:
            logger.error("periodical.payments_unreadable")
            rows = []  # 호의 누계로만 센다
        return costs.of_issue(issue.id, issue, rows)

    def spent_since(self, issue_id: str, at: str) -> float:
        """그 때부터 이 호에 낸 돈 — 도중에 꺼져 결과를 적지 못한 일의 비용을 안다."""
        try:
            rows = self._book.payments()[0]
        except PeriodicalUnreadable:
            logger.error("periodical.payments_unreadable")
            return 0
        return round(sum(p.usd for p in rows if p.issue == issue_id and p.at >= at), 6)

    # ── AI 가 쓴 글과 걸린 시간 ───────────────────────────
    def trail(self, issue_id: str) -> Trail:
        return self._book.trail(issue_id)

    def wrote(self, before: Issue, now: Issue, step: str) -> None:
        self._note(now.id, lambda t: self._texts(t, before, now, step))

    def ran(self, before: Issue | None, now: Issue | None, job: PeriodicalJob, usd: float) -> None:
        """뒤에서 돈 일 하나가 끝났다 — 끝까지 못 갔어도 저장된 데까지는 AI 가 쓴 것이다."""
        end = self._clock()
        run = StepRun(
            kind=job.kind,
            status=job.status,
            at=job.started_at,
            seconds=trails.seconds_between(job.started_at, end),
            usd=round(usd, 6),
        )

        def change(trail: Trail) -> Trail:
            if before is not None and now is not None:
                trail = self._texts(trail, before, now, job.kind)
            return trails.with_run(trail, run)

        if now is not None:
            self._note(now.id, change)

    def _texts(self, trail: Trail, before: Issue, now: Issue, step: str) -> Trail:
        old, new = (trails.lines_of(i.content, i.cover) for i in (before, now))
        return trails.after_step(trail, old, new, step, self._clock())

    def _note(self, issue_id: str, change: Callable[[Trail], Trail]) -> None:
        try:
            self._book.save_trail(issue_id, change(self._book.trail(issue_id)))
        except PeriodicalUnreadable:
            logger.error("periodical.trail_lost issue=%s", issue_id)

    def hand_edits(self, issue: Issue) -> Sequence[trails.HandEdit]:
        chosen = [t for topic in issue.cover.topics for t in (topic.title, topic.subtitle)]
        return trails.hand_edits(
            self.trail(issue.id), trails.lines_of(issue.content, issue.cover), chosen
        )
