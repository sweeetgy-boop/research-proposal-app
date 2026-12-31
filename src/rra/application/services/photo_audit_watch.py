"""주간 사진 점검의 차례 (ADR 0144) — 살피기 → 판정 → 상태 저장 → 관리자 알림. 고치는 일은 없다.

- 앱이 떠 있는 동안 `check_minutes` 마다 때가 됐는지 본다(`rules.is_due`). 생성 중이거나 정기 백업
  시간이면 시작하지 않고, 도중에 그렇게 되면 멈췄다 잇는다(`wait_minutes` 까지).
- 이상해 보인 사진은 `recheck_seconds` 뒤에 자리부터 다시 살핀다 — 읽는 동안 지워지거나 새로
  올라오거나 쓰는 중이던 사진을 상한 것으로 알리지 않는다.
- 자동 백업을 하지 않으면(`PhotoPlaces.backed_up` 이 False, ADR 0154) 원본과 처음 기록만 견준다.
- 알림함에 넣지 못한 글은 다음 확인 때 다시 넣는다. 상태는 파일과 메모리 양쪽에 둔다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Iterable

from rra.application.ports.clock import Clock
from rra.application.ports.notifier import NotifierPort
from rra.application.ports.photo_audit import (
    PhotoAuditPort,
    PhotoAuditStatePort,
    PhotoPlaces,
    PhotosInUse,
    WorkInProgress,
)
from rra.application.ports.task_runner import TaskRunner
from rra.domain.models.notification import MailNote, Notification
from rra.domain.rules import photo_audit as rules
from rra.domain.rules.photo_audit import PhotoAuditSettings, PhotoAuditState

logger = logging.getLogger("rra.backup")
LOOP_KEY = "photo-audit"
LOOK_AROUND = 200  # 사진 이만큼마다 생성 중인 것이 있는지 본다
HOLD_SECONDS = 60.0


class _GaveUp(Exception):
    """기다릴 만큼 기다렸다 — 다음에 처음부터."""


class PhotoAuditWatch:
    def __init__(
        self,
        photos: PhotoAuditPort,
        state: PhotoAuditStatePort,
        notifier: NotifierPort,
        cfg: PhotoAuditSettings,
        *,
        used: PhotosInUse,
        busy: WorkInProgress,
        tasks: TaskRunner,
        sleep: Callable[[float], Awaitable[None]],
        now: Clock,  # 서버의 벽시계 (시간대 없음)
    ) -> None:
        self.photos, self.store, self.notifier, self.cfg = photos, state, notifier, cfg
        self.used = used
        self.busy, self.tasks, self._sleep, self.now = busy, tasks, sleep, now
        self._state: PhotoAuditState | None = None
        self._saved: PhotoAuditState | None = None

    async def check(self) -> str:
        """fine(할 일 없음)·waiting(생성 중이거나 백업 시간)·done·failed."""
        if self._state is None:
            self._state = self._load()
        now = self.now()
        self._update(since=self._state.since or now)
        result = await self._audit() if rules.is_due(self._state, now, self.cfg) else "fine"
        await self._daily()
        now = self.now()  # 점검이 몇 시간 걸렸을 수 있다 — 방금 끝난 것을 늦었다고 하지 않는다
        if rules.is_late(self._state, now, self.cfg):
            self._update(told_late=True, tell=rules.late_text(self._state, now, self.cfg))
        await self._flush()
        return result

    async def _audit(self) -> str:
        try:
            if await self._must_wait():
                return "waiting"
            photos, stored, found = await self._compare()
        except _GaveUp:
            return "waiting"
        except Exception as exc:  # noqa: BLE001 — 폴더를 못 읽는다. 말없이 넘어가지 않는다
            logger.warning("photo_audit.failed error=%s", type(exc).__name__)
            tell = None if self._state.told_failed else rules.FAILED
            self._update(failed_on=self.now().date(), told_failed=True, tell=tell)
            return "failed"
        logger.info("photo_audit.done photos=%d found=%d", photos, sum(found.values()))
        self._update(
            done_at=self.now(),
            photos=photos,
            stored=stored,
            found=found,
            failed_on=None,
            told_failed=False,
            told_late=False,
            tell=rules.found_text(found) if found else None,
        )
        return "done"

    async def _compare(self) -> tuple[int, int, dict[str, int]]:
        """(사진 수, 창고의 사진 수, 찾은 것)."""
        waited = [0.0]
        keys, used, places, whole = await self._survey()
        odd = await self._odd(keys, places, used, waited)
        if odd or whole:
            await self._sleep(self.cfg.recheck_seconds)
            keys, used, places, whole = await self._survey()
            odd = await self._odd(odd, places, used, waited)
        # 창고가 비었으면 다시 찰 때까지 매주 알린다
        stored = self._state.stored if "no_store" in whole else places.stored
        return len(keys), stored, rules.count(odd.values()) | whole

    async def _survey(self) -> tuple[list[str], frozenset[str], PhotoPlaces, dict[str, int]]:
        # 제안서부터 읽는다 — 그 뒤에 올라온 사진은 자리에 있고, 지워진 제안서는 다시 볼 때 빠진다
        used = await asyncio.to_thread(self.used)
        places = await self.photos.places()
        keys = sorted(used.union(places.keys))
        whole = rules.whole_loss(
            self._state,
            photos=len(keys),
            stored=places.stored,
            has_source=places.has_source,
            broken_lists=places.broken_lists,
            backed_up=places.backed_up,
        )
        return keys, used, places, whole

    async def _odd(
        self,
        keys: Iterable[str],
        places: PhotoPlaces,
        used: Collection[str],
        waited: list[float],
    ) -> dict[str, str]:
        found: dict[str, str] = {}
        for turn, key in enumerate(keys):
            if turn % LOOK_AROUND == 0:
                await self._hold(waited)
            source, backup = await self.photos.look(key)
            verdict = rules.judge(
                source,
                backup,
                listed=key in places.listed,
                used=key in used,
                backed_up=places.backed_up,
            )
            if verdict != "ok":
                found[key] = verdict
            await self._sleep(self.cfg.pause_ms / 1000)
        return found

    async def _must_wait(self) -> bool:
        return rules.is_quiet(self.now(), self.cfg) or await asyncio.to_thread(self.busy)

    async def _hold(self, waited: list[float]) -> None:
        while await self._must_wait():
            if waited[0] >= self.cfg.wait_minutes * 60:
                raise _GaveUp
            await self._sleep(HOLD_SECONDS)
            waited[0] += HOLD_SECONDS

    async def _daily(self) -> None:
        """마지막 백업이 적어 둔 "기록과 맞지 않는 사진" — 늘었을 때만 알린다."""
        count = await self.photos.daily_doubtful()
        if count != self._state.told_doubtful:
            news = rules.is_more(count, self._state)
            self._update(told_doubtful=count, tell=rules.doubtful_text(count) if news else None)

    # ── 상태와 알림 ────────────────────────────────────────
    def _load(self) -> PhotoAuditState:
        try:
            return self.store.load()
        except Exception as exc:  # noqa: BLE001 — 못 읽으면 처음부터
            logger.warning("photo_audit.state_failed error=%s", type(exc).__name__)
            return PhotoAuditState()

    def _update(self, *, tell: str | None = None, **values: object) -> None:
        if tell:
            values["pending"] = [*self._state.pending, tell]
        self._state = self._state.model_copy(update=values)
        if self._state == self._saved:
            return
        try:
            self.store.save(self._state)
            self._saved = self._state
        except Exception as exc:  # noqa: BLE001 — 기록을 못 해도 점검은 한다
            logger.warning("photo_audit.state_failed error=%s", type(exc).__name__)

    async def _flush(self) -> None:
        while self._state.pending:
            text, *rest = self._state.pending
            deliveries = await self.notifier.notify(
                Notification(
                    audience="admin",
                    kind="system",
                    title=text,
                    link="/admin",
                    mail=MailNote(subject="사진 점검", lines=[text]),
                )
            )
            if any(d.channel == "admin" and d.status == "failed" for d in deliveries):
                return  # 다음 확인 때 다시
            self._update(pending=rest)

    async def _loop(self) -> None:
        while True:
            try:
                await self.check()
            except Exception as exc:  # noqa: BLE001 — 한 번 깨져도 다음 확인은 돈다
                logger.warning("photo_audit.check_failed error=%s", type(exc).__name__)
            await self._sleep(self.cfg.check_minutes * 60)

    def start(self) -> None:
        if not self.tasks.is_running(LOOP_KEY):
            self.tasks.submit(LOOP_KEY, self._loop())

    async def stop(self) -> None:
        if not self.tasks.cancel(LOOP_KEY):
            return
        try:
            await self.tasks.wait(LOOP_KEY)
        except asyncio.CancelledError:
            pass
