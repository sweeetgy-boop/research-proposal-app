"""주간 사진 점검의 흐름 (ADR 0144) — 가짜 사진·시계·알림."""

import json
from datetime import datetime, timedelta
from hashlib import sha256

import pytest

from rra.application.services import photo_audit_watch as service
from rra.application.services.photo_audit_watch import PhotoAuditWatch
from rra.domain.models.notification import Delivery
from rra.domain.rules.photo_audit import FAILED, PhotoAuditSettings
from tests.fakes import FakeTaskRunner
from tests.fakes_photo_audit import FakePhotoAudit, MemoryPhotoAuditState

SUNDAY = datetime(2027, 1, 3, 4, 30)
RUN = "20261230010203-0a1b2c3d"


def key(n):
    return f"staff-a/runs/{RUN}/{n:032x}"


def photo(n, body=b"photo"):
    truth = {"bytes": len(b"photo"), "sha256": sha256(b"photo").hexdigest()}
    return {f"{key(n)}.jpg": body, f"{key(n)}.json": json.dumps(truth).encode()}


class World:
    def __init__(self, count=3, now=SUNDAY):
        files = {rel: body for n in range(count) for rel, body in photo(n).items()}
        self.photos = FakePhotoAudit(files, files, files)
        self.state, self.now = MemoryPhotoAuditState(), now
        self.sent, self.slept, self.inbox = [], [], "sent"
        self.busy, self.used = lambda: False, frozenset
        self.asleep = lambda seconds: None

    async def notify(self, note):
        if self.inbox == "sent":
            self.sent.append(note)
        return [Delivery(channel="admin", status=self.inbox)]

    async def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += timedelta(seconds=seconds)
        self.asleep(seconds)

    def watch(self, **cfg):
        return PhotoAuditWatch(
            self.photos,
            self.state,
            self,
            PhotoAuditSettings(enabled=True, **cfg),
            used=lambda: self.used(),
            busy=lambda: self.busy(),
            tasks=FakeTaskRunner(),
            sleep=self.sleep,
            now=lambda: self.now,
        )

    @property
    def titles(self):
        return [note.title for note in self.sent]


async def test_nothing_wrong_is_remembered_not_told():
    w = World()
    assert await w.watch().check() == "done" and w.sent == []
    assert w.state.saved.photos == 3 and w.state.saved.done_at.date() == SUNDAY.date()
    assert w.photos.looked == [key(n) for n in range(3)] and w.slept == [0.02] * 3
    assert await w.watch().check() == "fine"  # 앱을 다시 띄워도


async def test_damage_is_one_notice_every_week_and_nothing_is_touched():
    w = World(4)
    w.photos.live |= photo(0, b"PHOTO")
    w.photos.store |= photo(1, b"phot")
    w.photos.live |= photo(2, b"x")
    w.photos.store |= photo(2, b"y")
    before = dict(w.photos.live), dict(w.photos.store)
    assert await w.watch().check() == "done"
    assert w.titles == [
        "주간 사진 점검: 원본의 사진이나 기록이 상한 것 1장, 백업의 사진이나 기록이 "
        "상한 것 1장, 원본과 백업 모두 상했거나 없는 것 1장. 고치지는 않았습니다."
    ]
    note = w.sent[0]
    assert (note.audience, note.user, note.link) == ("admin", None, "/admin")
    assert note.mail.lines == [note.title]
    assert RUN not in note.model_dump_json() and "staff" not in note.model_dump_json()
    assert (w.photos.live, w.photos.store) == before
    w.now = SUNDAY + timedelta(days=7)
    assert await w.watch().check() == "done" and w.titles == [w.titles[0]] * 2


async def test_photos_changing_while_it_reads_are_not_damage():
    """올라오는 중(기록이 아직 없음)·읽는 사이 지워짐·백업이 정리함 — 다시 보면 문제가 아니다."""
    w = World(3)
    full = photo(5)
    w.photos.live[f"{key(5)}.jpg"] = b"ph"  # 쓰는 중

    def change(k):
        if k == key(1):  # 제안서를 지웠다 — 사진부터 사라지고 기록이 아직 남은 틈
            w.photos.live.pop(f"{key(1)}.jpg", None)
        if k == key(2):  # 보관 수가 넘어 창고에서 정리됐는데 목록은 처음에 읽었다
            w.photos.store.pop(f"{key(2)}.jpg", None)

    def settle(seconds):
        if seconds == 60:
            w.photos.live |= full
            w.photos.live.pop(f"{key(1)}.json")
            w.photos.listed = {rel for rel in w.photos.listed if key(2) not in rel}

    w.photos.before, w.asleep = change, settle
    assert await w.watch().check() == "done" and w.sent == [] and w.state.saved.found == {}
    assert w.photos.looked[-3:] == [key(1), key(2), key(5)]  # 이상했던 것만 다시


async def test_waits_while_something_is_generating_and_resumes(monkeypatch):
    monkeypatch.setattr(service, "LOOK_AROUND", 1)
    w = World(2)
    w.busy = lambda: True
    assert await w.watch().check() == "waiting" and w.photos.looked == []
    turns = iter([False, False, True, True, False])  # 시작, 첫 장, 둘째 장 앞에서 두 번 기다림
    w.busy = lambda: next(turns)
    assert await w.watch().check() == "done" and w.slept.count(60) == 2


async def test_pauses_for_the_nightly_backup(monkeypatch):
    monkeypatch.setattr(service, "LOOK_AROUND", 1)
    w = World(2, now=datetime(2027, 1, 20, 2, 29, 59, 990_000))
    w.state.saved.done_at = datetime(2027, 1, 1, 5)  # 열흘 넘게 못 해 아무 때나 시작한 것
    assert await w.watch().check() == "done"
    assert w.now.time() >= datetime(2027, 1, 20, 4).time() and w.slept.count(60) >= 90


async def test_gives_up_waiting_and_starts_over_next_time(monkeypatch):
    monkeypatch.setattr(service, "LOOK_AROUND", 1)
    w = World(2)
    first = iter([False])
    w.busy = lambda: next(first, True)
    assert await w.watch(wait_minutes=5).check() == "waiting"
    assert w.slept.count(60) == 5 and w.state.saved.done_at is None
    w.busy = lambda: False
    assert await w.watch().check() == "done"


async def test_never_finishing_is_told_once():
    w = World()
    w.busy = lambda: True
    for _ in range(26):
        assert await w.watch().check() == "waiting" if w.now.hour == 4 else "fine"
        w.now += timedelta(days=1)
    assert len(w.sent) == 1 and "21일 넘게" in w.titles[0]
    w.busy = lambda: False
    assert await w.watch().check() == "done" and not w.state.saved.told_late


@pytest.mark.parametrize("what", ["folder", "busy"])
async def test_trouble_is_told_once_and_tried_again_the_next_day(what):
    w = World()

    def explode():
        raise PermissionError

    w.photos.broken = what == "folder"
    w.busy = explode if what == "busy" else w.busy
    assert await w.watch().check() == "failed" and await w.watch().check() == "fine"
    w.now += timedelta(days=1)
    assert await w.watch().check() == "failed" and w.titles == [FAILED]
    w.now += timedelta(days=1)
    w.photos.broken, w.busy = False, lambda: False
    assert await w.watch().check() == "done" and not w.state.saved.told_failed


async def test_notice_that_did_not_get_in_is_sent_later():
    w = World()
    w.photos.live |= photo(0, b"PHOTO")
    w.inbox = "failed"
    await w.watch().check()
    assert len(w.state.saved.pending) == 1
    w.inbox = "sent"
    assert await w.watch().check() == "fine" and len(w.sent) == 1
    assert await w.watch().check() == "fine" and len(w.sent) == 1


async def test_state_that_cannot_be_saved_does_not_repeat_while_the_app_is_up():
    w = World()
    w.photos.live |= photo(0, b"PHOTO")
    w.state.fails = True
    watch = w.watch()
    assert [await watch.check() for _ in range(3)] == ["done", "fine", "fine"]
    assert len(w.sent) == 1


async def test_daily_backup_count_is_told_when_it_grows():
    w = World(now=datetime(2027, 1, 4, 12))
    for doubtful, told in ((1, 1), (1, 1), (2, 2), (0, 2), (1, 3)):
        w.photos.doubtful = doubtful
        assert await w.watch().check() == "fine" and len(w.sent) == told
    assert "사진 1장" in w.titles[-1]


async def test_daily_count_already_in_the_weekly_notice_is_not_told_again():
    w = World()
    w.photos.live |= photo(0, b"P")
    w.photos.store |= photo(0, b"PP")
    w.photos.doubtful = 1
    watch = w.watch()
    assert await watch.check() == "done" and await watch.check() == "fine"
    w.photos.doubtful = 0
    await watch.check()
    w.photos.doubtful = 1
    await watch.check()
    assert len(w.sent) == 1


async def test_start_and_stop():
    w = World()
    watch = w.watch()
    watch.start()
    watch.start()
    await watch.stop()
    await watch.stop()


async def test_a_long_check_that_finished_is_not_called_late(monkeypatch):
    """시작할 때 22일째 — 합쳐 세 시간 가까이 멈췄다 끝나도 "하지 못했다"고 하지 않는다."""
    monkeypatch.setattr(service, "LOOK_AROUND", 1)
    w = World(1)
    w.state.saved.since = w.state.saved.done_at = SUNDAY - timedelta(days=22)
    waits = [False] + [True] * 170 + [False]
    w.busy = lambda: waits.pop(0)
    assert await w.watch().check() == "done" and w.sent == []
    assert w.now - SUNDAY > timedelta(minutes=169) and not w.state.saved.told_late


async def test_late_because_the_folder_cannot_be_read():
    w = World()
    w.photos.broken = True
    for _ in range(26):
        await w.watch().check()
        w.now += timedelta(days=1)
    assert len(w.sent) == 2 and w.titles[0] == FAILED
    assert "21일 넘게" in w.titles[1] and "읽지 못하고" in w.titles[1]


async def test_lost_source_is_told_but_deleted_proposals_are_not():
    w = World(3)
    for n in (0, 1):
        w.photos.live = {rel: b for rel, b in w.photos.live.items() if key(n) not in rel}
    w.used = lambda: frozenset([key(0), key(2)])  # 1번을 쓰던 제안서는 지웠다
    assert await w.watch().check() == "done" and w.state.saved.found == {"lost": 1}
    assert "제안서의 원본이 없는 것 1장" in w.titles[0]


async def test_proposal_deleted_while_it_reads_is_not_a_lost_photo():
    w = World(2)
    answers = [frozenset([key(0), key(1)]), frozenset([key(1)])]
    w.used = lambda: answers.pop(0)
    w.photos.live = {rel: b for rel, b in w.photos.live.items() if key(0) not in rel}
    assert await w.watch().check() == "done" and w.sent == [] and answers == []


async def test_photo_gone_from_everywhere_is_told_while_its_proposal_lives():
    w = World(1)
    w.used = lambda: frozenset([key(0), key(9)])
    assert await w.watch().check() == "done" and w.state.saved.found == {"both": 1}
    assert w.state.saved.photos == 2


async def test_empty_store_is_told_every_week_until_it_is_filled():
    w = World(2)
    assert await w.watch().check() == "done" and w.state.saved.stored == 2
    kept, w.photos.store, w.photos.listed = w.photos.store, {}, set()
    for week in (1, 2):
        w.now = SUNDAY + timedelta(days=7 * week)
        assert await w.watch().check() == "done" and len(w.sent) == week
        assert "백업 창고가 비어 있음" in w.titles[-1]
    w.photos.store, w.now = kept, SUNDAY + timedelta(days=21)
    assert await w.watch().check() == "done" and len(w.sent) == 2


async def test_no_photos_at_all_is_told_once_when_there_were_some():
    w = World(2)
    await w.watch().check()
    w.photos.live, w.photos.store, w.photos.listed = {}, {}, set()
    for week in (1, 2):
        w.now = SUNDAY + timedelta(days=7 * week)
        assert await w.watch().check() == "done" and len(w.sent) == 1
    assert "지난번 2장이 모두 없음" in w.titles[0]


async def test_a_list_being_written_is_not_broken():
    w = World(1)
    w.photos.broken_lists = 1

    def settle(seconds):
        w.photos.broken_lists = 0 if seconds == 60 else w.photos.broken_lists

    w.asleep = settle
    assert await w.watch().check() == "done" and w.sent == []
