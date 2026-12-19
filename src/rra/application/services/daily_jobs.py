"""하루 한 번 할 일 (ADR 0093) — **알림용**(기한 알림 등)이다. 자료 자동 수집에 쓰지 않는다.

기능은 `ctx.add_daily_job("<기능>", async fn(today) -> None)` 로 일 하나를 건다. API 프로세스가 떠
있는 동안 `check_minutes` 마다 확인해, 그 일이 오늘 아직 돌지 않았고 지금이 설정 시각(기본 08:00,
서버의 로컬 시각) 이후면 한 번 돌린다. 백업 시간대(기본 02:30~03:30)에는 돌리지 않는다.

- 마지막 실행 날짜는 `JobStatePort`(파일 `jobs.json`)에 남는다 — 프로세스를 다시 띄워도, 손으로
  돌려도(`rra notify run-daily`) 같은 날 두 번 돌지 않는다. 돌리기 **전에** "오늘 시작함"을 적고
  (`claim` — 읽고 쓰기를 한 번에), 적지 못하면 돌리지 않는다.
- 일 하나가 예외를 내거나 시간 제한(`job_timeout_minutes`)을 넘기면 **그 일만** 실패로 기록한다
  (이름·예외 종류만 로그). 다른 일은 그대로 돈다.
  실패한 일도 그날은 다시 돌리지 않는다(반쯤 보낸 알림을 되풀이하지 않게). 손으로 돌리는 명령도
  오늘 이미 돈 일은 건너뛰고, `--force` 일 때만 다시 돌린다.
- 주기 확인은 조립이 켠다(`periodic`). 가짜 모드·시험에서는 켜지 않고 시험이 `run_due(now)` 를
  직접 부른다(시계 주입).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from rra.application.ports.notifier import JobStatePort
from rra.application.ports.task_runner import TaskRunner
from rra.domain.models.notification import JobRun
from rra.domain.rules import notify as rules

logger = logging.getLogger("rra.notify.jobs")

DailyJob = Callable[[date], Awaitable[None]]


class QuietHours(Exception):
    """돌리지 않는 시간대(백업)라 손으로도 돌리지 않았다."""


@dataclass
class ManualRun:
    """손으로 돌린 결과 — 돌린 일과 건너뛴 일(오늘 이미 돌았거나 돌고 있다)."""

    ran: dict[str, JobRun] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)


LOOP_KEY = "notify-daily-jobs"


def _local_now() -> datetime:
    return datetime.now().astimezone()


async def _no_sleep(_seconds: float) -> None:
    return None


class DailyJobs:
    def __init__(
        self,
        state: JobStatePort,
        *,
        settings: rules.DailySettings | None = None,
        tasks: TaskRunner | None = None,
        now: Callable[[], datetime] = _local_now,
        sleep: Callable[[float], Awaitable[None]] = _no_sleep,
        periodic: bool = False,
        job_timeout: float | None = None,
    ) -> None:
        self.state = state
        self.settings = settings or rules.DailySettings()
        # 일 하나의 시간 제한(초) — 기본은 설정의 `job_timeout_minutes`
        self.job_timeout = (
            float(job_timeout)
            if job_timeout is not None
            else float(self.settings.job_timeout_minutes) * 60
        )
        self.tasks, self.now, self._sleep = tasks, now, sleep
        self.periodic = periodic
        self._jobs: dict[str, DailyJob] = {}
        self._labels: dict[str, str] = {}

    # ── 등록 ───────────────────────────────────────────────
    def add(self, name: str, fn: DailyJob, *, label: str = "") -> None:
        """일 하나를 건다. 이름은 기능 이름(소문자·숫자·밑줄) — 겹치면 ValueError(앱이 뜰 때)."""
        if not rules.is_job_name(name):
            raise ValueError(
                f"하루 한 번 할 일의 이름은 소문자로 시작하는 소문자·숫자·밑줄: {name!r}"
            )
        if name in self._jobs:
            raise ValueError(f"하루 한 번 할 일의 이름이 겹칩니다: {name}")
        if not callable(fn):
            raise TypeError(f"하루 한 번 할 일 {name} 은 async fn(today) 여야 합니다.")
        self._jobs[name] = fn
        self._labels[name] = rules.one_line(label, 40)

    @property
    def names(self) -> list[str]:
        return sorted(self._jobs)

    # ── 실행 ───────────────────────────────────────────────
    def _clocks(self) -> dict[str, Any]:
        return {
            "run_at": rules.parse_clock(self.settings.run_at),
            "quiet_from": rules.parse_clock(self.settings.quiet_from),
            "quiet_to": rules.parse_clock(self.settings.quiet_to),
        }

    @staticmethod
    def _last_date(run: JobRun | None) -> date | None:
        if run is None:
            return None
        try:
            return date.fromisoformat(run.date)
        except ValueError:
            return None

    def due(self, now: datetime | None = None) -> list[str]:
        """지금 돌릴 일의 이름(이름순)."""
        at = now or self.now()
        done = self.state.load()
        clocks = self._clocks()
        return [
            name
            for name in self.names
            if rules.job_due(self._last_date(done.get(name)), at, **clocks)
        ]

    def quiet(self, now: datetime | None = None) -> bool:
        """지금이 돌리지 않는 시간대(백업)인가."""
        at = now or self.now()
        clocks = self._clocks()
        clock = at.time().replace(tzinfo=None)
        return rules.in_quiet(clock, clocks["quiet_from"], clocks["quiet_to"])

    def _claim(self, name: str, at: datetime) -> bool:
        """오늘 이 일을 돌리겠다고 **먼저** 적는다 — 적지 못하면 돌리지 않는다. 일이 끝난 뒤에만
        적으면 기록을 못 쓴 날·도는 중에 프로세스가 꺼진 날에 같은 알림이 되풀이된다."""
        started = JobRun(date=at.date().isoformat(), at=at.isoformat(), status="started")
        try:
            return bool(self.state.claim(name, started))
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify.daily.state_failed job=%s error=%s", name, type(exc).__name__)
            return False

    async def _run_one(self, name: str, at: datetime) -> JobRun:
        today = at.date()
        status, error = "ok", ""
        try:
            # 끝나지 않는 일 하나가 나머지 일과 다음 날의 확인을 막지 않게 시간 제한을 둔다
            await asyncio.wait_for(self._jobs[name](today), timeout=self.job_timeout)
        except Exception as exc:  # noqa: BLE001 — 일 하나의 잘못이 다른 일을 막지 않게
            status, error = "failed", type(exc).__name__
            logger.warning("notify.daily.failed job=%s error=%s", name, error)
        run = JobRun(date=today.isoformat(), at=at.isoformat(), status=status, error=error)
        try:
            self.state.save(name, run)
        except Exception as exc:  # noqa: BLE001
            logger.warning("notify.daily.state_failed job=%s error=%s", name, type(exc).__name__)
        return run

    async def run_due(self, now: datetime | None = None) -> dict[str, JobRun]:
        """돌릴 때가 된 일만 돌린다 — {이름: 결과}. 일마다 그때의 시각으로 다시 본다(앞의 일이 오래
        걸려 돌리지 않는 시간대에 들어섰으면 남은 일은 다음 확인으로 미룬다)."""
        out: dict[str, JobRun] = {}
        for name in self.due(now):
            at = now or self.now()
            if name not in self.due(at) or not self._claim(name, at):
                continue
            out[name] = await self._run_one(name, at)
        return out

    async def run(
        self, name: str | None = None, *, now: datetime | None = None, force: bool = False
    ) -> ManualRun:
        """손으로 돌리기 — 시각 전이어도 돌린다. **오늘 이미 돈(또는 돌고 있는) 일은 건너뛴다**
        (`skipped`) — 같은 알림·메일이 두 번 나가지 않게. `force=True` 일 때만 다시 돌린다.
        돌리지 않는 시간대(백업)에는 손으로도 돌리지 않는다(QuietHours). 모르는 이름은 KeyError."""
        at = now or self.now()
        if name is not None and name not in self._jobs:
            raise KeyError(name)
        if self.quiet(at):
            raise QuietHours
        names = [name] if name is not None else self.names
        result = ManualRun()
        for item in names:
            if force:
                started = JobRun(date=at.date().isoformat(), at=at.isoformat(), status="started")
                try:
                    self.state.save(item, started)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "notify.daily.state_failed job=%s error=%s", item, type(exc).__name__
                    )
            elif not self._claim(item, at):
                result.skipped.append(item)
                continue
            result.ran[item] = await self._run_one(item, at)
        return result

    # ── 상태 ───────────────────────────────────────────────
    def status(self) -> dict[str, JobRun | None]:
        """{이름: 마지막 실행 또는 None} — 걸린 일 전부."""
        done = self.state.load()
        return {name: done.get(name) for name in self.names}

    def rows(self) -> list[dict[str, str]]:
        """화면용 — 이름표(없으면 빈 값)·마지막 실행 날짜·결과. 내부 이름은 주지 않는다."""
        out = []
        for name, run in self.status().items():
            out.append(
                {
                    "label": self._labels.get(name, ""),
                    "date": run.date if run else "",
                    "status": run.status if run else "",
                }
            )
        return out

    # ── 주기 확인 ──────────────────────────────────────────
    async def _loop(self) -> None:
        seconds = float(self.settings.check_minutes) * 60
        while True:
            await self._sleep(seconds)
            try:
                await self.run_due()
            except Exception as exc:  # noqa: BLE001 — 확인이 한 번 깨져도 다음 확인은 돈다
                logger.warning("notify.daily.check_failed error=%s", type(exc).__name__)

    def start(self) -> bool:
        """주기 확인을 띄운다(돌고 있는 루프 안에서). 켜지 않았거나 걸린 일이 없으면 False."""
        if not self.periodic or self.tasks is None or not self._jobs:
            return False
        if self.tasks.is_running(LOOP_KEY):
            return True
        self.tasks.submit(LOOP_KEY, self._loop())
        return True

    def stop(self) -> None:
        if self.tasks is not None:
            self.tasks.cancel(LOOP_KEY)
