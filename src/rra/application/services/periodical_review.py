"""다 만든 호를 찍어 보고 표로 모은다 (ADR 0153) — 읽기만 한다. 호·연구 후보·기록 어느 것도
쓰지 않고, AI 와 자료원을 부르지 않는다."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from rra.application.ports.periodical_store import PeriodicalUnreadable
from rra.application.services.periodical_desk import PeriodicalDesk
from rra.domain.models.periodical import Issue
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_review as rules
from rra.domain.rules.periodical_period import label as period_label


@dataclass(frozen=True)
class ReviewFiles:
    review: rules.Review
    files: dict[str, bytes]  # 파일 이름 → 내용. 글이 들어 있다


class PeriodicalReview:
    def __init__(self, desk: PeriodicalDesk, read_pages: Callable[[bytes], list[str]]):
        self._desk, self._read = desk, read_pages

    async def run(self, issue_id: str, against: str = "") -> ReviewFiles:
        """없는 호면 `PeriodicalNotFound`. `against` 는 나란히 볼 호."""
        files: dict[str, bytes] = {}
        one = await self._look(self._desk.get(issue_id), files)
        other = await self._look(self._desk.get(against), files) if against else None
        found = rules.review(one, other)
        title = f"정기 보고서 살펴보기 — {period_label(one.issue.period)}"
        files[f"{issue_id}.md"] = rules.markdown(title, found).encode()
        return ReviewFiles(found, files)

    async def _look(self, issue: Issue, files: dict[str, bytes]) -> rules.Looked:
        got, pages = await self._desk.check(issue.id), []
        problems = [*got.problems, *rules.study_problems(issue)]
        if issue.content is not None:
            pdf = await self._desk.pdf(issue)
            files[f"{issue.id}.pdf"] = pdf
            pages = await asyncio.to_thread(self._read, pdf)
            problems += rules.foot_problems(layout.sheet(issue, self._desk.settings), pages)
        try:
            trail, edits = self._desk.records.trail(issue.id), self._desk.records.hand_edits(issue)
        except PeriodicalUnreadable:
            trail, edits = None, ()
        return rules.Looked(
            issue=issue,
            problems=problems,
            advice=got.advice,
            pages=len(pages),
            trail=trail,
            edits=edits if trail and trail.texts else (),
            cost=self._desk.cost(issue),
        )
