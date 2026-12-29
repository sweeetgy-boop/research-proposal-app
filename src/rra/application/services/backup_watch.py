"""빠진 정기 백업 따라잡기 (ADR 0129) — 앱이 뜨면 뒤에서 한 번, 그 뒤 `check_minutes` 마다 살펴본다.

- 정기 백업(launchd)은 그대로다. 여기서는 빠졌을 때만 같은 백업을 한 번 한다. 배포로 앱을 다시
  띄워도 최근 정기 시각 뒤의 온전한 사본이 있으면 아무것도 하지 않는다.
- 관리자 알림: 바로 백업했으면 한 번(빠진 날 + 백업한 시각). 못 했으면 처음 한 번과 된 뒤 한 번 —
  사이의 재시도는 알리지 않는다(못 하는 동안 새로 빠진 날이 생기거나 까닭이 달라지면 한 번 더).
- 만든 사본이 온전하지 않으면(원본 자료 손상) 따로 알리고 하루에 한 번만 다시 한다.
- 다른 백업이 돌고 있으면 기다린다. `busy_minutes` 가 지나도 끝나지 않으면 한 번 알린다 — 그
  프로세스를 끝내지는 않는다.
- 알림을 관리자 알림함에 넣지 못했으면 다음 확인 때 다시 넣는다. 알림 기능이 꺼져 있어도 백업은
  한다.
- 폴더를 살피거나 자리를 재다가 오류가 나도 "못 했다"로 다뤄 알린다 — 말없이 넘어가지 않는다.
- 상태는 파일과 메모리 양쪽에 둔다 — 저장 공간이 차서 파일을 못 써도 떠 있는 동안은 되풀이해
  알리지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from rra.application.ports.backup_watch import BackupFolderPort, BackupRunnerPort, WatchStatePort
from rra.application.ports.notifier import NotifierPort
from rra.application.ports.task_runner import TaskRunner
from rra.domain.models.notification import MailNote, Notification
from rra.domain.rules import backup_schedule as rules
from rra.domain.rules.backup_schedule import BackupCopy, BackupSettings, WatchState

logger = logging.getLogger("rra.backup")
LOOP_KEY = "backup-watch"


class BackupWatch:
    def __init__(
        self,
        folder: BackupFolderPort,
        runner: BackupRunnerPort,
        state: WatchStatePort,
        notifier: NotifierPort,
        cfg: BackupSettings,
        *,
        tasks: TaskRunner,
        sleep: Callable[[float], Awaitable[None]],
        now: Callable[[], datetime],
    ) -> None:
        self.folder, self.runner, self.store = folder, runner, state
        self.notifier, self.cfg = notifier, cfg
        self.tasks, self._sleep, self.now = tasks, sleep, now
        self._state: WatchState | None = None
        self._unsaved = False  # 파일에 못 적었다 — 메모리에만 있다

    def _load(self) -> WatchState:
        try:
            return self.store.load()
        except Exception as exc:  # noqa: BLE001 — 못 읽으면 처음부터 본다
            logger.warning("backup.watch.state_failed error=%s", type(exc).__name__)
            return WatchState()

    def _save(self, state: WatchState) -> None:
        if state == self._state and not self._unsaved:
            return
        self._state, self._unsaved = state, True
        try:
            self.store.save(state)
            self._unsaved = False
        except Exception as exc:  # noqa: BLE001 — 기록을 못 해도 백업은 한다
            logger.warning("backup.watch.state_failed error=%s", type(exc).__name__)

    async def check(self) -> str:
        """한 번 살펴본다. fine(할 일 없음)·filled(빠진 날이 이미 채워져 알림만)·waiting(다시 해 볼
        때가 아님)·busy(다른 백업이 도는 중)·ok·disk·failed·timeout·
        damaged(사본이 온전하지 않음)."""
        if self._state is None:
            self._state = self._load()
        now = self.now()
        try:
            copies = await self.folder.copies()
        except Exception as exc:  # noqa: BLE001 — 폴더를 못 읽는다. 빠졌는지 모르니 알린다
            logger.warning("backup.watch.folder_failed error=%s", type(exc).__name__)
            if not rules.may_try(self._state, now, self.cfg):
                return "waiting"
            await self._failed(self._state, "failed", now)
            return "failed"
        verdict = rules.judge(copies, now, self.cfg, seen=self._state.seen)
        today = now.date()  # 시계가 앞으로 갔던 때 적힌 앞날은 버린다
        state = self._state.model_copy(
            update={
                "seen": self._state.seen or verdict.last,
                "missed": sorted(
                    {d for d in self._state.missed if d <= today} | set(verdict.missed)
                ),
                "none_left": self._state.none_left or verdict.last is None,
            }
        )
        if not verdict.due and verdict.last is not None:
            return await self._close(state, verdict.last, "filled" if state.open else "fine")
        self._save(state)
        if not rules.may_try(state, now, self.cfg):
            return "waiting"
        result, last = await self._backup(copies)
        if last is not None:
            return await self._close(state, last, "ok")
        if result == "busy":
            await self._wait_for_other(state, now)
        else:
            await self._failed(state, result, now)
        return result

    async def _backup(self, before: list[BackupCopy]) -> tuple[str, datetime | None]:
        """(결과, 새로 생긴 온전한 사본의 시각). 끝났다는 말만 믿지 않고 사본을 다시 본다."""
        try:
            return await self._run_backup(before)
        except Exception as exc:  # noqa: BLE001 — 자리를 못 재거나 새 사본을 못 읽는다
            logger.warning("backup.watch.folder_failed error=%s", type(exc).__name__)
            return "failed", None

    async def _run_backup(self, before: list[BackupCopy]) -> tuple[str, datetime | None]:
        free, size = await self.folder.space()
        if not rules.enough_space(free, size, self.cfg):
            return "disk", None
        result = await self.runner.run(self.cfg.timeout_minutes * 60)
        if result != "ok":
            return result, None
        copies = await self.folder.copies()
        after = rules.judge(copies, self.now(), self.cfg, seen=None)
        if after.last is None or after.due:
            return rules.why_no_copy(before, copies), None
        return "ok", after.last

    async def _close(self, state: WatchState, last: datetime, result: str) -> str:
        if state.open and not await self._notify(rules.done_text(state, last)):
            self._save(state.model_copy(update={"tried_at": None}))
            return result  # 알림함에 넣지 못했다 — 다음 확인 때 다시
        self._save(WatchState(seen=last))
        return result

    async def _wait_for_other(self, state: WatchState, now: datetime) -> None:
        state = state.model_copy(update={"busy_since": rules.waiting_since(state, now)})
        if rules.stuck(state.busy_since, now, self.cfg):
            await self._tell_failed(state, "busy")
        else:
            self._save(state)

    async def _failed(self, state: WatchState, why: str, now: datetime) -> None:
        tried = {"tried_at": now, "tried_why": why, "busy_since": None}
        await self._tell_failed(state.model_copy(update=tried), why)

    async def _tell_failed(self, state: WatchState, why: str) -> None:
        logger.warning("backup.watch.failed reason=%s days=%d", why, len(state.missed))
        text = rules.failed_text(state, why, self.cfg)
        if rules.is_news(state, why) and await self._notify(text):
            told = {
                "told": list(state.missed),
                "told_none": state.none_left,
                "told_why": [*state.told_why, *({why} - set(state.told_why))],
            }
            state = state.model_copy(update=told)
        self._save(state)

    async def _notify(self, text: str) -> bool:
        """관리자 알림함에 넣었거나 알림 기능이 꺼져 있으면 True."""
        deliveries = await self.notifier.notify(
            Notification(
                audience="admin",
                kind="system",
                title=text,
                link="/admin",
                mail=MailNote(subject="정기 백업이 빠졌습니다", lines=[text]),
            )
        )
        return not any(d.channel == "admin" and d.status == "failed" for d in deliveries)

    async def _loop(self) -> None:
        while True:
            try:
                await self.check()
            except Exception as exc:  # noqa: BLE001 — 한 번 깨져도 다음 확인은 돈다
                logger.warning("backup.watch.check_failed error=%s", type(exc).__name__)
            await self._sleep(self.cfg.check_minutes * 60)

    def start(self) -> None:
        """뒤에서 돌기 시작한다 — 앱이 뜨는 것을 기다리게 하지 않는다."""
        if not self.tasks.is_running(LOOP_KEY):
            self.tasks.submit(LOOP_KEY, self._loop())

    async def stop(self) -> None:
        """앱이 꺼진다 — 돌고 있던 백업도 멈춘다(쓰다 만 것은 사본이 되지 않는다)."""
        if not self.tasks.cancel(LOOP_KEY):
            return
        try:
            await self.tasks.wait(LOOP_KEY)
        except asyncio.CancelledError:
            pass
