"""예약 실행 — 초안까지만, 한 번만, 있는 것은 덮지 않고. 소식과 글은 지어낸 것."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from rra.adapters.periodicals.memory_store import MemoryPeriodicalSchedule
from rra.application.ports.periodical_store import PeriodicalUnreadable
from rra.application.ports.periodical_writer import AiLimitReached, WriterFailed
from rra.application.ports.server_work import ServerWorkPort
from rra.application.services.periodical_desk import CannotFix, PeriodicalRejected, Step
from rra.application.services.scheduled_drafts import ScheduleBoard, ScheduleBusy, ScheduledDrafts
from rra.domain.models.notification import Delivery
from rra.domain.models.periodical import ScheduledTry, SourceFailure, SourceFind, WeekChoice
from rra.domain.models.periodical_content import DeepArticle, FieldPage, MonthFlow
from rra.domain.models.periodical_settings import ScheduleSettings, ScheduleSlot
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules.periodical_flow import SCHEDULE_OWNER
from rra.domain.rules.periodical_schedule import FAIL_LABELS, KST
from tests.periodicals import (
    OWNER,
    FakeDownSource,
    FakePeriodicalSource,
    FakePeriodicalWriter,
    desk,
    ready,
    settings,
    shape,  # noqa: F401
)

pytestmark = pytest.mark.usefixtures("shape")  # 종전 모양과 새 모양에서 모두
LANES = settings().lanes
OLD_TRY = {"issue", "at", "result", "cost_usd", "told", "notices"}  # 앞 버전은 모르는 칸을 거절한다
W, M = "weekly-20270125", "monthly-202701"
WEDNESDAY = datetime(2027, 2, 3, 1, 0, tzinfo=KST)
MONDAY = datetime(2027, 2, 1, 1, 0, tzinfo=KST)


def cfg(weekly=True, monthly=False, *, staff_notices=True, **update):
    schedule = ScheduleSettings(
        staff_notices=staff_notices,
        weekly=ScheduleSlot(enabled=weekly, weekday="mon", at="01:00"),
        monthly=ScheduleSlot(enabled=monthly, weekday="wed", at="01:00"),
        **update,
    )
    return settings(schedule=schedule)


class Notes:
    def __init__(self, status="sent"):
        self.sent, self.status, self.drained = [], status, 0

    async def notify(self, notification):
        self.sent.append(notification)
        return [Delivery(channel="inapp", status=self.status)]

    async def drain(self):
        self.drained += 1


class Locks:
    """기다릴 때마다 다음 것으로 넘어간다."""

    def __init__(self, *states):
        self.states = list(states) or [set()]

    def running(self):
        return self.states[0]


def quiet_sources():
    return {"fake": FakePeriodicalSource()}


def made(conf=None, now=MONDAY, **update):
    parts = {"book": MemoryPeriodicalSchedule(), "others": Locks(), "notifier": Notes()}
    slept = []
    clock = [now]

    async def sleep(seconds):
        slept.append(seconds)
        clock[0] += timedelta(seconds=seconds)
        if len(parts["others"].states) > 1:
            parts["others"].states.pop(0)

    for name in list(parts):
        parts[name] = update.pop(name, parts[name])
    registered = update.pop("registered", lambda owner: True)
    d = update.pop("desk", None) or desk(
        settings=conf or cfg(), **{"sources": quiet_sources(), **update}
    )
    drafts = ScheduledDrafts(
        desk=d,
        create=d.open,
        registered=registered,
        now=lambda: clock[0],
        clock=lambda: "2027-02-01T00:00:00+00:00",
        sleep=sleep,
        drain=parts["notifier"].drain,
        stop_every=0.01,
        **parts,
    )
    drafts.slept, drafts.at = slept, clock
    return drafts


def results(done):
    return [(t.issue, t.result) for t in done]


async def test_a_weekly_draft_is_made_once_and_left_for_a_person():
    drafts = made()
    drafts.book.watch("staff-a", True)
    done = await drafts.run()
    assert results(done) == [(W, "made")] and done[0].cost_usd > 0
    issue = drafts.desk.get(W)
    assert issue.content and issue.cover.topics and issue.status == "draft"
    assert not issue.cover.images and not issue.cover.topic  # 그림과 주제는 사람이 고른다
    assert issue.created_by == issue.updated_by == SCHEDULE_OWNER
    [note] = drafts.notifier.sent
    assert (note.audience, note.user, note.letter) == ("user", "staff-a", "periodical_ready")
    assert note.link == f"/trends/periodicals/{W}"
    assert W not in note.title and not any(i.title in note.title for i in issue.items)
    assert await drafts.run() == [] and len(drafts.notifier.sent) == 1
    assert drafts.notifier.drained == 2


async def test_nothing_happens_when_switched_off():
    drafts = made(cfg(weekly=False), now=WEDNESDAY)
    assert await drafts.run() == [] and drafts.desk.store.ids() == []


async def test_an_issue_that_exists_is_left_alone_without_a_word():
    drafts = made()
    drafts.desk.open(OWNER, "weekly", MONDAY.date() - timedelta(days=3))
    before = drafts.desk.get(W)
    assert results(await drafts.run()) == [(W, "existed")]
    assert drafts.desk.get(W) == before and drafts.notifier.sent == []


async def test_a_published_issue_is_left_as_it_was():
    drafts = made()
    issue = await ready(drafts.desk, day=MONDAY.date() - timedelta(days=3))
    await drafts.desk.fix(OWNER, W, base_version=issue.version)
    before = drafts.desk.get(W).model_dump_json()
    assert results(await drafts.run()) == [(W, "existed")]
    assert drafts.desk.get(W).model_dump_json() == before and drafts.notifier.sent == []


async def test_with_nobody_watching_the_admin_is_told():
    drafts = made()
    await drafts.run()
    assert [(n.audience, n.user) for n in drafts.notifier.sent] == [("admin", None)]


async def test_staff_who_asked_before_are_not_told_while_it_is_off():
    drafts = made(cfg(staff_notices=False))
    drafts.book.watch("staff-a", True)
    await drafts.run()
    assert [(n.audience, n.user) for n in drafts.notifier.sent] == [("admin", None)]
    assert drafts.book.watchers() == ["staff-a"]  # 켠 기록은 남는다


async def test_a_notice_left_for_staff_goes_to_the_admin_once_it_is_off():
    drafts = made(cfg(staff_notices=False))
    left = {"staff-a": "", "staff-b": "mailed"}
    drafts.book.begin(ScheduledTry(issue=W, at="1"))
    drafts.book.finish(ScheduledTry(issue=W, at="1", result="made", notices=left))
    await drafts.run()
    assert [n.audience for n in drafts.notifier.sent] == ["admin"]


async def test_a_removed_staff_number_is_not_the_only_receiver():
    drafts = made(registered=lambda owner: owner == "staff-a")
    drafts.book.watch("staff-gone", True)
    await drafts.run()
    assert [n.audience for n in drafts.notifier.sent] == ["admin"]
    drafts = made(registered=lambda owner: owner == "staff-a")
    for owner in ("staff-gone", "staff-a"):
        drafts.book.watch(owner, True)
    await drafts.run()
    assert [n.user for n in drafts.notifier.sent] == ["staff-a"]


class Boxes(Notes):
    """알림함에 넣지 못하는 사람이 있다. 메일은 달리 하지 말라고 하지 않으면 나간다."""

    def __init__(self, *failing):
        super().__init__()
        self.failing, self.mails = set(failing), []

    async def notify(self, notification):
        self.sent.append(notification)
        who = notification.user or "admin"
        if not notification.inbox_only:
            self.mails.append(who)
        return [
            Delivery(channel="inapp", status="failed" if who in self.failing else "sent"),
            Delivery(channel="mail", status="skipped" if notification.inbox_only else "queued"),
        ]


@pytest.mark.parametrize("watching", [(), ("staff-a", "staff-b")])
async def test_only_the_one_who_was_missed_is_told_again_and_not_by_mail(watching):
    missed = "staff-b" if watching else "admin"
    drafts = made(notifier=Boxes(missed))
    for owner in watching:
        drafts.book.watch(owner, True)
    [found] = await drafts.run()
    assert not found.told and drafts.notifier.mails == list(watching or ["admin"])
    drafts.notifier.sent.clear()
    drafts.book.watch("staff-new", True)  # 나중에 켠 사람에게 지난 알림을 보내지 않는다
    await drafts.run()  # 아직도 넣지 못한다
    drafts.notifier.failing.clear()
    await drafts.run()
    assert [n.user or "admin" for n in drafts.notifier.sent] == [missed, missed]
    assert drafts.notifier.mails == list(watching or ["admin"])
    assert drafts.book.tries()[0].told
    await drafts.run()
    assert len(drafts.notifier.sent) == 2


async def test_a_finished_draft_whose_result_was_not_written_is_not_called_unfinished():
    drafts = made()
    finish, drafts.book.finish = drafts.book.finish, BrokenBook()._fail
    assert results(await drafts.run()) == [(W, "made")]
    assert drafts.book.tries()[0].result == "running"
    drafts.book.finish = finish
    assert await drafts.run() == []
    assert [(t.result, t.told) for t in drafts.book.tries()] == [("made", True)]
    assert [n.letter for n in drafts.notifier.sent] == ["periodical_ready"]


async def test_a_draft_cut_off_before_the_words_is_still_called_unfinished():
    drafts = made()
    drafts.book.begin(ScheduledTry(issue=W, at="1"))
    drafts.desk.open(SCHEDULE_OWNER, "weekly", MONDAY.date() - timedelta(days=3))
    await drafts.desk.do(SCHEDULE_OWNER, W, Step("find"))
    await drafts.run()
    [found] = drafts.book.tries()
    assert found.result == "failed" and drafts.desk.get(W).items
    assert drafts.book.whys() == {W: "cut_off"} and found.cost_usd > 0  # 꺼지기 전에 든 돈
    assert [n.letter for n in drafts.notifier.sent] == ["periodical_unfinished"]


class BrokenBook(MemoryPeriodicalSchedule):
    def __init__(self, *broken):
        super().__init__()
        for name in broken:
            setattr(self, name, self._fail)

    def _fail(self, *args):
        raise PeriodicalUnreadable("지어낸 까닭")


@pytest.mark.parametrize("why", ["watchers", "registered"])
async def test_receivers_that_cannot_be_read_stop_neither_turn(why):
    def broken(owner):
        raise ValueError(owner)

    more = {"book": BrokenBook("watchers")} if why == "watchers" else {"registered": broken}
    drafts = made(cfg(monthly=True), now=WEDNESDAY, **more)
    if why == "registered":
        drafts.book.watch("staff-a", True)
    assert results(await drafts.run()) == [(W, "made"), (M, "no_weeklies")]
    assert [n.audience for n in drafts.notifier.sent] == ["admin", "admin"]
    assert all("읽지 못해 관리자에게" in n.title for n in drafts.notifier.sent)
    assert all(t.told for t in drafts.book.tries())


async def test_a_notice_that_breaks_does_not_stop_the_next_turn():
    class Broken(Notes):
        async def notify(self, notification):
            raise RuntimeError

    drafts = made(cfg(monthly=True), now=WEDNESDAY, notifier=Broken())
    assert results(await drafts.run()) == [(W, "made"), (M, "no_weeklies")]
    assert not any(t.told for t in drafts.book.tries())


async def test_a_result_that_cannot_be_written_does_not_stop_the_next_turn():
    drafts = made(cfg(monthly=True), now=WEDNESDAY, book=BrokenBook("finish"))
    assert results(await drafts.run()) == [(W, "made"), (M, "no_weeklies")]


@pytest.mark.parametrize("part", ["tries", "hold", "begin"])
async def test_a_broken_record_makes_nothing_and_tells_the_admin_once_a_day(part):
    drafts = made(book=BrokenBook(part))
    assert await drafts.wait() is False
    for _ in range(2):
        with pytest.raises(PeriodicalUnreadable):
            await drafts.run()
    assert drafts.desk.store.ids() == []
    [note] = drafts.notifier.sent
    assert (note.audience, note.letter) == ("admin", "periodical_unfinished")
    assert "예약 기록" in note.title
    drafts.at[0] = MONDAY + timedelta(days=1)
    with pytest.raises(PeriodicalUnreadable):
        await drafts.run()
    assert len(drafts.notifier.sent) == 2 and not drafts.book.held()


class Empty(FakePeriodicalSource):
    async def find(self, lane, period, fields):
        return SourceFind(asked=[self.id])


async def test_no_news_leaves_no_empty_issue():
    drafts = made(sources={"fake": Empty()})
    assert results(await drafts.run()) == [(W, "no_items")]
    assert drafts.desk.store.ids() == []
    [note] = drafts.notifier.sent
    assert (note.letter, note.link) == ("periodical_nothing", "/trends/periodicals")


async def test_unreachable_sources_are_asked_again_and_then_it_is_a_failure():
    drafts = made(sources={"fake_down": FakeDownSource()})
    assert results(await drafts.run()) == [(W, "failed")]
    assert drafts.slept == [300, 300] and drafts.desk.store.ids() == []
    assert drafts.notifier.sent[0].letter == "periodical_unfinished"
    assert drafts.book.whys() == {W: "sources"} and drafts.book.tries()[0].cost_usd == 0
    assert "연결하지 못했습니다" in drafts.notifier.sent[0].title


class HalfDown(FakePeriodicalSource):
    """하나는 처음부터 되고, 하나는 두 번째부터 된다. 관련 없는 소식과 요약하지 못한 소식도 있다."""

    def __init__(self, id, down=0):
        self.id, self.down, self.asked = id, down, 0

    async def find(self, lane, period, fields):
        self.asked += 1
        if self.asked <= self.down:
            failed = SourceFailure(source=self.id, reason="connection")
            return SourceFind(asked=[self.id], failed=[failed])
        got = await super().find(lane, period, fields)
        items = [
            i.model_copy(
                update={
                    "source": self.id,
                    "title": f"{self.id} {lane} {n}번째 {i.title}",
                    "url": f"https://news.example/{self.id}/{lane}/{n}",
                }
            )
            for n, i in enumerate(got.items)
        ]
        return got.model_copy(update={"asked": [self.id], "items": items})


class Counted(FakePeriodicalWriter):
    def __init__(self):
        self.given = []

    async def summarize(self, items, *, spending, fields=()):
        self.given += [i.url for i in items]
        got = await super().summarize(items, spending=spending, fields=fields)
        got = list(got)
        for n, i in enumerate(items):
            if i.url.endswith("/0"):
                got[n] = replace(got[n], related=False)
            elif i.url.endswith("/1"):
                got[n] = None  # 검사에 걸려 요약을 받지 못했다
        return got


async def test_asking_a_source_again_never_sends_the_same_news_to_the_ai():
    writer = Counted()
    sources = {"up": HalfDown("up"), "late": HalfDown("late", down=len(LANES))}
    drafts = made(sources=sources, writer=writer)
    assert results(await drafts.run()) == [(W, "made")] and drafts.slept == [300]
    assert len(writer.given) == len(set(writer.given))
    assert {u.split("/")[3] for u in writer.given} == {"up", "late"}  # 새로 온 것은 요약한다
    urls = {i.url for i in drafts.desk.get(W).items}
    assert not any(u.endswith("/0") for u in urls)  # 관련 없다고 본 것은 되살아나지 않는다


class SlowNetwork(FakePeriodicalSource):
    """막 깨어나 통신망이 아직 없다 — 두 번째부터 된다."""

    def __init__(self):
        self.asked = 0

    async def find(self, lane, period, fields):
        self.asked += 1
        if self.asked <= 4:
            failed = SourceFailure(source=self.id, reason="connection")
            return SourceFind(asked=[self.id], failed=[failed])
        return await super().find(lane, period, fields)


async def test_the_network_coming_up_late_after_waking():
    drafts = made(sources={"fake": SlowNetwork()})
    assert results(await drafts.run()) == [(W, "made")]
    assert drafts.slept == [300] and drafts.desk.get(W).picks


async def test_a_source_that_refuses_is_not_asked_again():
    class Refusing(FakePeriodicalSource):
        async def find(self, lane, period, fields):
            return SourceFind(
                asked=[self.id], failed=[SourceFailure(source=self.id, reason="no_key")]
            )

    drafts = made(sources={"fake": FakePeriodicalSource(), "no": Refusing()})
    assert results(await drafts.run()) == [(W, "made")] and drafts.slept == []


async def test_the_cost_cap_stops_before_the_next_call_and_keeps_what_was_made():
    drafts = made(cfg(max_cost_usd=0.02))
    done = await drafts.run()
    assert results(done) == [(W, "cost_cap")] and done[0].cost_usd <= 0.03
    issue = drafts.desk.get(W)
    assert issue.items and not issue.cover.topics
    [note] = drafts.notifier.sent
    assert note.letter == "periodical_unfinished" and note.link.endswith(W)
    assert "비용 상한" in note.title  # 알림함에만 — 메일은 letter 의 글이다


async def test_a_failed_step_keeps_the_steps_before_it():
    class Broken(FakePeriodicalWriter):
        async def write(self, *args, **kwargs):
            raise RuntimeError("지어낸 소식의 글")

    drafts = made(writer=Broken())
    assert results(await drafts.run()) == [(W, "failed")]
    assert drafts.desk.get(W).items and drafts.desk.get(W).content is None
    assert drafts.book.whys() == {W: "other"}
    spent = drafts.desk.records.cost(drafts.desk.get(W))
    for later in range(1, 7):  # 날마다 불려도 저절로 다시 하지 않는다 — 돈도 더 들지 않는다
        drafts.at[0] = MONDAY + timedelta(days=later)
        assert await drafts.run() == [] and not drafts.put_off()
    assert drafts.desk.records.cost(drafts.desk.get(W)) == spent


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (WriterFailed("지어낸 까닭"), "ai"),
        (AiLimitReached("지어낸 까닭"), "ai_limit"),
        (PeriodicalUnreadable("지어낸 까닭"), "not_saved"),
        (OSError(28, "/지어낸/경로"), "not_saved"),
        (KeyError("model-name"), "other"),
    ],
)
async def test_why_it_failed_is_kept_apart_from_the_old_record(error, why):
    class Broken(FakePeriodicalWriter):
        async def write(self, *args, **kwargs):
            raise error

    drafts = made(writer=Broken())
    [found] = await drafts.run()
    assert found.result == "failed" and drafts.book.whys() == {W: why}
    assert set(found.model_dump()) == OLD_TRY  # 앞 버전이 읽는 기록의 꼴은 그대로다
    [note] = drafts.notifier.sent
    assert note.title.endswith(FAIL_LABELS[why]) and "지어낸" not in note.title


async def test_a_disk_that_stops_saving_is_said_so():
    drafts = made()
    save = drafts.desk.store.save

    def full(issue, **kwargs):
        if issue.content is not None:
            raise PeriodicalUnreadable("지어낸 까닭")
        return save(issue, **kwargs)

    drafts.desk.store.save = full
    assert results(await drafts.run()) == [(W, "failed")]
    assert drafts.book.whys() == {W: "not_saved"}


async def test_logs_hold_no_text(caplog):
    caplog.set_level("DEBUG")
    drafts = made()
    await drafts.run()
    issue = drafts.desk.get(W)
    assert all(i.title not in caplog.text and i.outlet not in caplog.text for i in issue.items)


class Meddled(FakePeriodicalWriter):
    """쓰는 사이에 화면에서 무슨 일이 있었다."""

    def __init__(self, act):
        self.act, self.desk = act, None

    async def summarize(self, items, *, spending, fields=()):
        out = await super().summarize(items, spending=spending, fields=fields)
        self.act(self.desk)
        await asyncio.sleep(0.1)
        return out


async def test_a_person_pressing_stop_ends_it_quietly():
    writer = Meddled(lambda d: d.stop(W))
    drafts = made(writer=writer)
    writer.desk = drafts.desk
    assert results(await drafts.run()) == [(W, "taken")]
    assert drafts.desk.store.job(W).status == "stopped" and not drafts.desk.store.alive(W)
    assert drafts.notifier.sent == []


async def test_a_person_who_took_over_between_steps_is_not_overwritten():
    drafts = made()
    do = drafts.desk.do

    async def then_picked(owner, issue_id, step, **kwargs):
        job = await do(owner, issue_id, step, **kwargs)
        if step.kind == "find":
            i = drafts.desk.get(issue_id)
            drafts.desk.pick(OWNER, i.id, base_version=i.version, picks=i.picks[:1], lead="")
        return job

    drafts.desk.do = then_picked
    assert results(await drafts.run()) == [(W, "taken")]
    issue = drafts.desk.get(W)
    assert issue.updated_by == OWNER and len(issue.picks) == 1 and issue.content is None


async def test_too_long_is_a_failure():
    class Stuck(FakePeriodicalWriter):
        async def write(self, *args, **kwargs):
            await asyncio.sleep(60)

    drafts = made(cfg(limit_minutes=0.005), writer=Stuck())
    [found] = await drafts.run()
    assert found.result == "failed" and drafts.book.whys() == {W: "time"}
    assert found.cost_usd > 0  # 멈추기 전에 든 돈
    assert not drafts.desk.store.alive(W)


async def test_only_one_run_at_a_time():
    drafts = made()
    claim = drafts.book.hold()
    with pytest.raises(ScheduleBusy):
        await drafts.run()
    assert drafts.desk.store.ids() == [] and drafts.notifier.sent == []
    claim.release()
    assert results(await drafts.run()) == [(W, "made")] and not drafts.book.held()


async def test_a_run_that_died_is_reported_once_and_not_repeated():
    drafts = made()
    drafts.book.begin(ScheduledTry(issue=W, at="1"))
    drafts.desk.open(SCHEDULE_OWNER, "weekly", MONDAY.date() - timedelta(days=3))
    assert await drafts.run() == []
    assert [(t.result, t.told) for t in drafts.book.tries()] == [("failed", True)]
    assert drafts.desk.store.ids() == []  # 아무것도 담지 못한 호
    assert [n.letter for n in drafts.notifier.sent] == ["periodical_unfinished"]
    await drafts.run()
    assert len(drafts.notifier.sent) == 1


async def test_a_notice_that_could_not_be_put_anywhere_is_tried_next_time():
    drafts = made(notifier=Notes(status="failed"))
    await drafts.run()
    assert not drafts.book.tries()[0].told
    drafts.notifier.status = "sent"
    await drafts.run()
    assert drafts.book.tries()[0].told and len(drafts.notifier.sent) == 2
    assert drafts.notifier.sent[1].letter == "periodical_ready"


# ── 백업·배포와 겹칠 때 ──────────────────────────────────
async def test_waits_for_the_backup_and_the_deploy():
    drafts = made(others=Locks({"backup"}, {"backup"}, set()))
    assert isinstance(drafts.others, ServerWorkPort)
    assert await drafts.wait() is False and drafts.slept == [30, 30]
    drafts = made(others=Locks({"backup", "deploy"}, set()))
    assert await drafts.wait() is True  # 코드가 바뀌었다


@pytest.mark.parametrize("kind", ["backup", "deploy", "generate", "periodical"])
async def test_a_work_that_goes_on_past_the_window_leaves_the_turn_for_the_next_night(kind):
    drafts = made(others=Locks({kind}))
    assert await drafts.wait() is False
    assert sum(drafts.slept) == 150 * 60  # 01:00 부터 03:30 까지
    assert await drafts.run() == [] and drafts.put_off()
    assert drafts.book.tries() == [] and drafts.desk.store.ids() == []  # 차례를 쓰지 않았다
    assert drafts.notifier.sent == []
    drafts.others.states = [set()]
    drafts.at[0] = MONDAY + timedelta(days=1)
    assert await drafts.wait() is False
    assert results(await drafts.run()) == [(W, "made")] and not drafts.put_off()
    drafts.at[0] = MONDAY + timedelta(days=2)
    assert await drafts.run() == []


@pytest.mark.parametrize("hour", [0, 4, 9, 23])
async def test_called_outside_the_window_it_starts_nothing_and_keeps_the_turn(hour):
    """컴퓨터를 켜거나 깨웠을 때 — 차례는 다음 01:00 에 한다."""
    drafts = made(now=(MONDAY + timedelta(days=1)).replace(hour=hour))
    assert await drafts.wait() is False and drafts.slept == []
    assert await drafts.run() == [] and drafts.put_off() and drafts.book.tries() == []


async def test_a_work_that_begins_during_the_first_turn_holds_the_second_one_back():
    """배포는 도는 예약을 기다린다 — 우리도 기다리면 서로 기다리게 된다."""
    drafts = made(cfg(monthly=True), now=WEDNESDAY)
    draft = drafts._draft

    async def then_a_deploy(turn, going):
        drafts.others.states = [{"deploy"}]
        return await draft(turn, going)

    drafts._draft = then_a_deploy
    assert results(await drafts.run()) == [(W, "made")] and drafts.slept == []
    assert drafts.put_off() and [t.issue for t in drafts.book.tries()] == [W]


async def test_the_second_turn_does_not_start_after_the_window():
    drafts = made(cfg(monthly=True), now=WEDNESDAY.replace(hour=3, minute=20))
    draft = drafts._draft

    async def slow(turn, going):
        drafts.at[0] += timedelta(minutes=40)
        return await draft(turn, going)

    drafts._draft = slow
    assert results(await drafts.run()) == [(W, "made")] and drafts.put_off()


async def test_does_not_wait_when_there_is_nothing_to_do():
    drafts = made(cfg(weekly=False), others=Locks({"backup"}))
    assert await drafts.wait() is False and drafts.slept == []


# ── 월간 ───────────────────────────────────────────────
async def monthly(weeks=(1, 5, 12, 19)):
    d = desk(settings=cfg(weekly=False, monthly=True), sources=quiet_sources())
    for day in weeks:
        i = await ready(d, day=WEDNESDAY.date().replace(month=1, day=day))
        await d.fix(OWNER, i.id, base_version=i.version)
    return made(desk=d, now=WEDNESDAY)


class Counting(FakePeriodicalSource):
    def __init__(self):
        self.weeks = []

    async def find(self, lane, period, fields):
        self.weeks.append(period.start.day)
        return await super().find(lane, period, fields)


async def test_a_monthly_uses_only_fixed_weeklies_and_leaves_the_open_week_to_a_person():
    drafts = await monthly()
    drafts.desk.sources["fake"] = source = Counting()
    assert results(await drafts.run()) == [(M, "made")]
    assert source.weeks == [] and drafts.slept == []  # 아무 주도 새로 찾지 않는다
    d, issue = drafts.desk, drafts.desk.get(M)
    assert len(issue.made_from) == 4 and issue.content and issue.plan.topic
    assert not any(i.published.value.day >= 26 for i in issue.items)
    assert [(w.start.day, w.choice, w.looked) for w in issue.weeks] == [(25, "", False)]
    # 초안에 보이고, 정하기 전에는 확정되지 않는다
    sheet = layout.sheet(issue, d.settings)
    assert sheet.empty_line(date(2027, 1, 25)) == "아직 확정되지 않은 주"
    assert "아직 확정되지 않은 주: 5주." in sheet.notes
    assert flow.steps(issue)[1].state == "now"
    [told] = [p for p in flow.fix_problems(issue, d.settings) if p.code == "weeks"]
    assert "5주" in told.text
    # 버튼은 고르기 전에 찾지 않는다. 새로 찾기로 한 뒤에는 그 주만 찾는다
    with pytest.raises(PeriodicalRejected):
        await d.do(OWNER, M, Step("find"))
    week = [WeekChoice(start=date(2027, 1, 25), choice="find", looked=True)]
    issue = d.choose_weeks(OWNER, M, base_version=issue.version, weeks=week)
    assert month.waiting(issue)  # 고르기만 하고 아직 찾지 않았다
    before = issue.content
    assert (await d.do(OWNER, M, Step("find"))).status == "done"
    issue = d.get(M)
    assert set(source.weeks) == {25} and not month.waiting(issue) and issue.content == before
    said = "5주는 확정한 주간호가 없어 자료를 새로 찾았습니다."
    assert said in flow.advice(issue, d.settings)


async def test_going_on_after_leaving_the_week_out_keeps_what_a_person_wrote():
    drafts = await monthly()
    await drafts.run()
    d, issue = drafts.desk, drafts.desk.get(M)
    body = issue.content.model_copy(deep=True)
    title = body.highlights[0].title
    title.text = "담당자가 고친 가상의 제목"
    issue = d.edit(OWNER, M, base_version=issue.version, content=body)
    week = [WeekChoice(start=date(2027, 1, 25), choice="skip")]
    issue = d.choose_weeks(OWNER, M, base_version=issue.version, weeks=week)
    assert not month.waiting(issue)
    assert not any(p.code == "weeks" for p in flow.fix_problems(issue, d.settings))
    await d.do(OWNER, M, Step("find"))
    with pytest.raises(PeriodicalRejected) as e:
        await d.do(OWNER, M, Step("write"))
    assert e.value.code == "hand_written"
    assert d.get(M).content.highlights[0].title.text == title.text


async def test_a_month_without_any_fixed_weekly_is_opened_but_not_written():
    drafts = await monthly(weeks=())
    drafts.desk.sources["fake"] = source = Counting()
    [found] = await drafts.run()
    assert (found.result, found.cost_usd, source.weeks) == ("no_weeklies", 0, [])
    issue = drafts.desk.get(M)  # 호는 남는다 — 버튼으로 새로 찾아 만든다
    assert issue.content is None and not issue.items and not issue.found_at
    assert all(not w.choice for w in drafts.desk.week_choices(issue))
    [note] = drafts.notifier.sent
    assert note.letter == "periodical_no_weeklies" and note.link.endswith(M)
    assert "확정된 주간호가 없어" in note.title
    assert await drafts.run() == [] and drafts.desk.get(M) == issue


async def test_a_month_of_fixed_weeklies_only_asks_nothing_and_says_nothing():
    drafts = await monthly(weeks=(1, 5, 12, 19, 26))
    drafts.desk.sources = {"fake_down": FakeDownSource()}
    assert results(await drafts.run()) == [(M, "made")] and drafts.slept == []
    issue = drafts.desk.get(M)
    assert not month.waiting(issue) and flow.steps(issue)[1].state == "done"
    assert not any("새로 찾" in a for a in flow.advice(issue, drafts.desk.settings))


class CapInTheMiddle(FakePeriodicalWriter):
    """묶음 몇 개를 쓰고 비용 상한에 닿았다."""

    def __init__(self, **blank):
        self.blank = blank

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        if got.kind == "monthly":
            spending.spent_usd = spending.limit_usd or 1
            pages = [FieldPage(field=p.field, label=p.label) for p in got.field_pages]
            got = got.model_copy(update={**self.blank, "field_pages": pages})
        return got


NO_REST = {
    **{"deep": DeepArticle(), "flow": MonthFlow()},
    **{"news": [], "insights": [], "proposals": []},
}


async def test_the_parts_written_before_the_cost_cap_stay_and_the_empty_ones_are_named():
    drafts = await monthly()
    drafts.desk._writer = CapInTheMiddle(**NO_REST)
    [found] = await drafts.run()
    assert found.result == "cost_cap"
    issue = drafts.desk.get(M)
    assert issue.content.highlights and not issue.cover.topics
    [note] = drafts.notifier.sent
    [advice] = [a for a in flow.advice(issue, drafts.desk.settings) if "글이 없는 묶음" in a]
    names = parts.PARTS[1:]
    if fields.by_ai(issue):  # 새 모양은 분야별 소식·시사점 대신 분야마다 한 묶음이다
        names = [n for n in parts.names_of(issue.content)[1:] if n in flow.to_write(issue, cfg())]
        assert len(names) > 4
    for name in names:
        assert name in note.title and name in advice
    assert parts.GLANCE not in note.title and "비용 상한" in note.title
    assert note.letter == "periodical_unfinished"  # 메일에는 까닭도 묶음도 없다


async def test_nothing_written_before_the_cost_cap_is_a_plain_stop():
    drafts = await monthly()
    drafts.desk._writer = CapInTheMiddle(highlights=[], **NO_REST)
    assert results(await drafts.run()) == [(M, "cost_cap")]
    assert drafts.desk.get(M).content is None
    assert "글이 없는 묶음" not in drafts.notifier.sent[0].title


# ── 화면 ───────────────────────────────────────────────
def test_the_board_shows_a_dead_run_as_failed():
    book = MemoryPeriodicalSchedule()
    book.begin(ScheduledTry(issue=W, at="1"))
    board = ScheduleBoard(book, cfg(), now=lambda: MONDAY, issues=list, spent=lambda i, at: 0.7)
    week, month = board.status()
    assert week.last.result == "failed" and week.enabled and week.next_at.day == 8
    assert (week.why, week.last.cost_usd) == (FAIL_LABELS["cut_off"], 0.7)
    assert (month.enabled, month.next_at, month.last) == (False, None, None)
    claim = book.hold()
    assert board.status()[0].last.result == "running" and board.status()[0].why == ""
    claim.release()


def test_the_board_shows_a_turn_that_never_ran_unless_a_person_made_it():
    book, have = MemoryPeriodicalSchedule(), []
    late = MONDAY + timedelta(days=7, hours=8)
    board = ScheduleBoard(
        book,
        cfg(monthly=True, starts_on=MONDAY.date()),
        now=lambda: late,
        issues=lambda: have,
        spent=lambda i, at: 0,
    )
    assert [row.missed for row in board.status()] == [W, ""]
    have.append(W)
    assert board.status()[0].missed == ""


async def test_the_schedule_never_picks_checks_or_publishes():
    drafts = made()
    await drafts.run()
    issue = drafts.desk.get(W)
    assert issue.published == 0 and issue.number is None and issue.fixed_at == ""
    assert not issue.cover.topic and not issue.studies
    with pytest.raises(CannotFix):  # 담당자가 고르고 확인하기 전에는 확정되지 않는다
        await drafts.desk.fix(OWNER, W, base_version=issue.version)


async def test_the_app_can_still_use_a_desk_step_after_a_scheduled_run():
    drafts = made()
    await drafts.run()
    job = await drafts.desk.do(OWNER, W, Step("topics"))
    assert job.status == "done"
