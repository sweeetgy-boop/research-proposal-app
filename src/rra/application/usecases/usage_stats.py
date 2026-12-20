"""사용 실적 집계 유스케이스 (ADR 0101) — 관리자 화면 "사용 실적" 탭.

**새로 쌓는 기록이 없다.** 이미 저장된 것을 읽기만 한다:

- 제안서: `RunStorePort.list_users()` → `list_runs(user)` 의 만든 시각·마지막 저장 시각·마무리 시각
- 작업 문서·과제: `list_docs(user)`(종류·만든 시각·마지막 저장 시각), `list_projects(user)`(착수일·
  완료예정일을 정한 과제) — 과제 폴더가 꺼져 있으면 읽지 않는다(그 칸은 빈칸)
- ② 유사과제 확인: 기존 선택 기록(`FeedbackReaderPort.choice_rows`, `rra feedback stats` 가 읽는 것)
- 오류·건의: 그 기능의 `count(since, until)` — 꺼져 있으면 빈칸
- 시험 계정: `TrialAccountsPort.is_test_owner(소유자 키)` — 기본 제외, include_test 면 포함

파일을 많이 읽으므로 읽기는 스레드에서 하고(`asyncio.to_thread`), 읽은 사건 목록은 memo_seconds
동안 다시 읽지 않는다(기간·묶음이 달라도 같은 목록에서 센다). 소유자 키는 사람 수를 셀 때만 쓰고
결과·로그에 내보내지 않는다. AI 호출 없음.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from rra.application.ports.feedback_reader import FeedbackReaderPort
from rra.application.ports.run_store import RunStorePort
from rra.application.ports.usage_sources import FeedbackCountPort, TrialAccountsPort
from rra.domain.models.usage_stats import UsageMark, UsageSettings, UsageSummary
from rra.domain.rules import usage_stats as rules

logger = logging.getLogger(__name__)

RUN_LIMIT = 1_000_000  # 한 사람의 제안서 목록 상한 — 사실상 전부


class NoTrialAccounts:
    """시험 계정 판별을 쓸 수 없을 때(가짜 모드 등) — 아무도 시험 계정이 아니다."""

    def is_test_owner(self, owner: str) -> bool:
        return False


class UsageStats:
    def __init__(
        self,
        store: RunStorePort,
        *,
        settings: UsageSettings,
        choices: FeedbackReaderPort | None = None,
        trial: TrialAccountsPort | None = None,
        work_docs: bool = True,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        self.store = store
        self.settings = settings
        self.choices = choices
        self.trial = trial or NoTrialAccounts()
        self.work_docs = work_docs
        self.monotonic = monotonic
        self._memo: dict[bool, tuple[float, list[UsageMark], bool]] = {}
        self._lock = asyncio.Lock()

    def __repr__(self) -> str:  # 저장소 경로 등을 남기지 않는다
        return f"UsageStats(work_docs={self.work_docs})"

    # ── 읽기 (스레드) ──────────────────────────────────────
    def _read(self, include_test: bool) -> tuple[list[UsageMark], bool]:
        marks: list[UsageMark] = []
        skipped = 0
        for user in self.store.list_users():
            try:
                for state in self.store.list_runs(user, RUN_LIMIT):
                    marks += rules.run_marks(
                        user,
                        created_at=state.created_at,
                        updated_at=state.updated_at,
                        finalized_at=state.finalized_at,
                    )
                if self.work_docs:
                    for doc in self.store.list_docs(user):
                        marks += rules.doc_marks(
                            user, doc.kind, created_at=doc.created_at, updated_at=doc.updated_at
                        )
                    for project in self.store.list_projects(user):
                        marks += rules.project_marks(
                            user,
                            has_dates=bool(project.started_on or project.due_on),
                            created_at=project.created_at,
                            updated_at=project.updated_at,
                        )
            except (OSError, ValueError, LookupError):
                skipped += 1  # 그 사람의 폴더를 읽지 못했다 — 건너뛰고 건수만 남긴다
        if skipped:
            logger.warning("usage.read.skipped users=%d", skipped)
        found = False
        if self.choices is not None:
            rows = self.choices.choice_rows()
            found = rows.found
            marks += rules.choice_marks(rows.rows, include_test=include_test)
        marks = rules.drop_test_owners(marks, self.trial.is_test_owner, include_test=include_test)
        return marks, found

    async def _marks(self, include_test: bool) -> tuple[list[UsageMark], bool]:
        async with self._lock:
            now = self.monotonic()
            hit = self._memo.get(include_test)
            if hit is not None and now - hit[0] < self.settings.memo_seconds:
                return hit[1], hit[2]
            marks, found = await asyncio.to_thread(self._read, include_test)
            self._memo[include_test] = (self.monotonic(), marks, found)
            return marks, found

    # ── 질의 ──────────────────────────────────────────────
    def period(self, since: date | None, until: date | None, group: str | None, *, today: date):
        """기간·묶음 확인 — 받을 수 없으면 rules.PeriodRejected(화면 문구)."""
        period = rules.check_period(
            since,
            until,
            today=today,
            default_days=self.settings.default_days,
            max_days=self.settings.max_days,
        )
        return period, rules.check_group(group, self.settings.default_group)

    async def __call__(
        self,
        since: date | None = None,
        until: date | None = None,
        group: str | None = None,
        *,
        today: date,
        include_test: bool = False,
        feedback: FeedbackCountPort | Any = None,
    ) -> UsageSummary:
        period, grouping = self.period(since, until, group, today=today)
        marks, found = await self._marks(include_test)
        summary = rules.summarize(
            marks,
            period,
            grouping,
            work_docs=self.work_docs,
            choices_found=found,
            include_test=include_test,
        )
        counts = None
        if feedback is not None:
            try:
                raw = await feedback.count(period.since, period.until)
                counts = {"bug": int(raw.get("bug", 0)), "idea": int(raw.get("idea", 0))}
            except Exception as exc:  # noqa: BLE001 — 오류·건의를 못 읽어도 나머지는 보인다
                logger.warning("usage.feedback.failed error=%s", type(exc).__name__)
        return summary.model_copy(update={"feedback": counts})
