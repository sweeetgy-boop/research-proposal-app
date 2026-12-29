"""빠진 정기 백업 따라잡기의 흐름 (ADR 0129) — 가짜 시계·폴더·백업."""

import asyncio
from datetime import date, datetime, timedelta

import pytest

from rra.application.services.backup_watch import LOOP_KEY, BackupWatch
from rra.domain.models.notification import Delivery
from rra.domain.rules.backup_schedule import BackupCopy, BackupSettings, WatchState
from tests.fakes import FakeTaskRunner


def d(day, hour=3, minute=30):
    return datetime(2026, 12, day, hour, minute)


class World:
    """폴더·백업·상태·알림을 한데 — 앱을 다시 띄우는 것은 `watch()` 를 새로 부르는 것."""

    def __init__(self, *days, now):
        self.at = [d(x) for x in days]
        self.now = now
        self.result = "ok"
        self.free, self.size = 1 << 40, 1000
        self.runs = 0
        self.saved = WatchState()
        self.save_fails = False
        self.sent = []
        self.inbox = "sent"

    async def copies(self):
        return [BackupCopy(str(at), at, True) for at in self.at]

    async def space(self):
        return self.free, self.size

    async def run(self, timeout):
        assert timeout == 1200
        self.runs += 1
        if self.result == "ok":
            self.at.append(self.now)
        return "ok" if self.result == "lie" else self.result

    def load(self):
        return self.saved

    def save(self, state):
        if self.save_fails:
            raise OSError
        self.saved = WatchState.model_validate_json(state.model_dump_json())

    async def notify(self, note):
        if self.inbox == "off":
            return []
        if self.inbox == "sent":
            self.sent.append(note)
        return [Delivery(channel="admin", status=self.inbox)]

    def watch(self, **kw):
        kw = {"tasks": FakeTaskRunner(), "sleep": asyncio.sleep, **kw}
        cfg = BackupSettings(enabled=True)
        return BackupWatch(self, self, self, self, cfg, now=lambda: self.now, **kw)


async def test_missed_day_is_backed_up_and_told_once_even_after_restart():
    w = World(23, 24, now=d(25, 9))
    assert await w.watch().check() == "ok"
    assert w.runs == 1 and len(w.sent) == 1
    note = w.sent[0]
    assert note.audience == "admin" and note.user is None and note.link == "/admin"
    assert note.title == "정기 백업이 빠졌습니다: 12월 25일. 12월 25일 09:30에 백업을 마쳤습니다."
    assert note.mail.lines == [note.title]
    for _ in range(2):  # 다시 띄워도
        assert await w.watch().check() == "fine"
    assert w.runs == 1 and len(w.sent) == 1


async def test_nothing_to_do_after_a_regular_backup():
    w = World(27, 28, now=d(28, 14))
    assert await w.watch().check() == "fine" and w.runs == 0 and not w.sent
    assert w.saved.seen == d(28)


async def test_app_stays_up_and_the_regular_backup_fails_that_night():
    w = World(27, now=d(28, 3, 0))
    watch = w.watch()
    assert await watch.check() == "fine"
    w.now = d(28, 4, 0)
    assert await watch.check() == "fine" and w.runs == 0  # 여유 안
    w.now = d(28, 4, 30)
    assert await watch.check() == "ok" and w.runs == 1 and len(w.sent) == 1


async def test_hole_already_filled_by_the_regular_backup_is_told_without_another_backup():
    w = World(24, now=d(24, 9))
    await w.watch().check()
    w.at.append(d(26))
    w.now = d(26, 3, 33)
    assert await w.watch().check() == "filled"
    assert w.runs == 0 and [n.title for n in w.sent] == [
        "정기 백업이 빠졌습니다: 12월 25일. 12월 26일 03:30에 백업을 마쳤습니다."
    ]
    assert await w.watch().check() == "fine" and len(w.sent) == 1


@pytest.mark.parametrize("why", ["failed", "timeout", "lie"])
async def test_failure_retries_on_the_interval_and_tells_only_first_and_last(why):
    w = World(24, now=d(25, 9))
    w.result = why
    await w.watch().check()
    assert w.runs == 1 and len(w.sent) == 1 and "못했습니다" in w.sent[0].title
    w.now += timedelta(minutes=30)
    assert await w.watch().check() == "waiting" and w.runs == 1
    for _ in range(3):
        w.now += timedelta(minutes=60)
        await w.watch().check()
    assert w.runs == 4 and len(w.sent) == 1  # 사이의 재시도는 알리지 않는다
    w.result = "ok"
    w.now += timedelta(minutes=60)
    assert await w.watch().check() == "ok"
    assert len(w.sent) == 2 and "마쳤습니다" in w.sent[1].title


async def test_another_missed_day_while_failing_is_told_once_more():
    w = World(24, now=d(25, 9))
    w.result = "failed"
    watch = w.watch()
    await watch.check()
    w.now = d(26, 9)
    await watch.check()
    w.now = d(26, 11)
    await watch.check()
    assert ["25일~26일(2일)" in n.title for n in w.sent] == [False, True]


async def test_low_disk_skips_the_backup_and_says_so():
    w = World(24, now=d(25, 9))
    w.free = 100
    assert await w.watch().check() == "disk"
    assert w.runs == 0 and "저장 공간이 모자랍니다" in w.sent[0].title


async def test_busy_means_wait_without_a_notice_or_a_retry_delay():
    w = World(24, now=d(25, 9))
    w.result = "busy"
    watch = w.watch()
    assert await watch.check() == "busy" and not w.sent
    w.at.append(d(25, 9))  # 돌고 있던 백업이 끝났다
    assert await watch.check() == "filled" and w.runs == 1 and len(w.sent) == 1


async def test_first_ever_backup():
    w = World(now=d(28, 9))
    assert await w.watch().check() == "ok"
    assert w.sent[0].title.startswith("정기 백업 사본이 하나도 없었습니다.")
    assert await w.watch().check() == "fine" and len(w.sent) == 1


async def test_notice_off_still_backs_up_and_a_failed_inbox_is_tried_again():
    w = World(24, now=d(25, 9))
    w.inbox = "off"
    assert await w.watch().check() == "ok" and not w.saved.open

    w = World(24, now=d(25, 9))
    w.inbox = "failed"
    assert await w.watch().check() == "ok" and w.saved.missed == [date(2026, 12, 25)]
    w.inbox = "sent"
    assert await w.watch().check() == "filled" and w.runs == 1 and len(w.sent) == 1


async def test_unwritable_state_does_not_repeat_the_notice_while_the_app_is_up():
    w = World(24, now=d(25, 9))
    w.result, w.save_fails = "failed", True
    watch = w.watch()
    for _ in range(3):
        await watch.check()
        w.now += timedelta(minutes=60)
    assert w.runs == 3 and len(w.sent) == 1


async def test_loop_checks_at_once_survives_an_error_and_stops():
    w = World(24, now=d(25, 9))
    naps = []

    async def sleep(seconds):
        naps.append(seconds)
        if len(naps) == 2:
            await asyncio.Event().wait()
        await asyncio.sleep(0)

    async def broken():
        raise OSError

    good, w.copies = w.copies, broken
    from rra.adapters.runs import AsyncioTaskRunner

    tasks = AsyncioTaskRunner()
    watch = w.watch(tasks=tasks, sleep=sleep)
    watch.start()
    watch.start()  # 두 번 불러도 하나
    assert w.runs == 0  # 앱이 뜨는 것을 붙잡지 않는다
    await asyncio.sleep(0)
    w.copies = good
    for _ in range(20):
        await asyncio.sleep(0)
    assert naps == [1800, 1800] and w.runs == 1
    await watch.stop()
    assert not tasks.is_running(LOOP_KEY)
    await watch.stop()
