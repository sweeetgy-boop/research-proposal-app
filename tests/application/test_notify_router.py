"""알림 갈래 정하기 (ADR 0093) — 가짜 갈래로. 주소는 모두 지어낸 것."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import pytest

from rra.adapters import system
from rra.adapters.fake.notify import MemoryAdminInbox, MemoryInbox
from rra.application.ports.notifier import NotifierPort
from rra.application.services.notify_router import NotifyRouter
from rra.domain.models.notification import MailNote, Notification, NotifyPrefs
from rra.domain.rules import notify as rules
from tests.fakes import FakeMailSender, FakeTaskRunner
from tests.ids import new_notification_id

STAFF = "staff-0123456789ab"
ADDRESS = "fixture-not-a-person-01@korail.com"
ADMIN_TO = "fixture-admin@example.com"
APP = "https://studio.example.com"
READY = rules.MailSetup(ready=True, admin_ready=True)
T0 = datetime(2026, 12, 19, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def tick(self, seconds):
        self.now += timedelta(seconds=seconds)


class Kit:
    def __init__(self, *, setup=READY, mail=None, admin_to=ADMIN_TO, **settings):
        self.inbox, self.admin_inbox = MemoryInbox(), MemoryAdminInbox()
        self.mail = mail if mail is not None else FakeMailSender()
        self.tasks, self.clock = FakeTaskRunner(), Clock()
        self.slept: list[float] = []
        self.router = NotifyRouter(
            inbox=self.inbox,
            prefs=self.inbox,
            admin_inbox=self.admin_inbox,
            mail=self.mail,
            failures=self.admin_inbox,
            tasks=self.tasks,
            setup=setup,
            settings=rules.NotifySettings(**settings),
            app_url=APP,
            admin_to=admin_to,
            clock=self.clock,
            sleep=self._sleep,
            new_token=system.new_token,
        )

    async def _sleep(self, seconds):
        self.slept.append(seconds)

    async def drain(self):
        """뒤에서 보내는 메일이 다시 보내기까지 끝나기를 기다린다."""
        return await self.router.drain()

    async def settle(self):
        """기다리지 않고 갈 수 있는 데까지만 — 뒤의 일이 몇 걸음 나아가게 차례를 넘긴다."""
        for _ in range(20):
            await asyncio.sleep(0)


def user_note(**over) -> Notification:
    base = dict(
        audience="user",
        user=STAFF,
        kind="deadline",
        title="지어낸 과제 — 착수보고회 7일 전",
        link="/projects/p-0123456789ab",
    )
    return Notification(**{"id": new_notification_id(), **base, **over})


def admin_note(**over) -> Notification:
    base = dict(
        audience="admin",
        kind="feedback",
        title="오류 또는 건의 — 초안 화면",
        link="/admin",
        actor=STAFF,
        mail=MailNote(subject="[Research Studio] 오류 또는 건의 — 초안 화면", lines=["시험 내용"]),
    )
    return Notification(**{"id": new_notification_id(), **base, **over})


QUEUED = ("mail", "queued", "")


class HeldMail(FakeMailSender):
    """풀어 줄 때까지 응답하지 않는 메일 서버 — 동시에 몇 통을 보내는지도 센다."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.release = asyncio.Event()
        self.active = self.peak = 0

    async def send(self, to, subject, body):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await self.release.wait()
            await super().send(to, subject, body)
        finally:
            self.active -= 1


def pairs(deliveries):
    return [(d.channel, d.status, d.reason) for d in deliveries]


async def test_router_is_a_notifier_port():
    assert isinstance(Kit().router, NotifierPort)


async def test_without_mail_settings_only_the_inbox_gets_it():
    setup = rules.MailSetup(False, False, missing=rules.MAIL_SETTING_NAMES)
    kit = Kit(setup=setup, mail=FakeMailSender(ready=False))
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    out = await kit.router.notify(user_note())
    assert pairs(out) == [("inapp", "sent", ""), ("mail", "skipped", "mail_not_ready")]
    assert not kit.router.mail_ready and kit.router.pending == 0
    await kit.drain()
    assert kit.mail.attempts == 0
    [stored] = kit.inbox.items(STAFF)
    assert stored.created_at == T0.isoformat() and not stored.read


async def test_user_mail_needs_address_optin_and_staff_account():
    kit = Kit()
    out = await kit.router.notify(user_note())  # 주소 미등록
    assert pairs(out) == [("inapp", "sent", ""), ("mail", "skipped", "no_address")]
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS, mail_off=True))  # 받지 않기
    out = await kit.router.notify(user_note())
    assert pairs(out)[1] == ("mail", "skipped", "mail_off")
    kit.inbox.save_prefs("guest-demo", NotifyPrefs(email=ADDRESS))  # 공용 계정
    out = await kit.router.notify(user_note(user="guest-demo"))
    assert pairs(out) == [("inapp", "sent", ""), ("mail", "skipped", "not_staff")]
    await kit.drain()
    assert kit.mail.sent == [] and len(kit.inbox.items(STAFF)) == 2


async def test_user_mail_is_the_fixed_text_whatever_the_notification_says():
    kit = Kit()
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    note = user_note(
        title="지어낸 비밀 과제명 — 시험 문서 제목",
        mail=MailNote(subject="문서 제목을 실어 보려는 시도", lines=["문서 본문 한 줄"]),
    )
    out = await kit.router.notify(note)
    assert pairs(out) == [("inapp", "sent", ""), QUEUED]
    assert await kit.drain() == 1
    [mail] = kit.mail.sent
    assert mail["to"] == ADDRESS
    assert (mail["subject"], mail["body"]) == rules.user_mail(APP)
    assert mail["body"] == f"확인할 것이 있습니다.\n\n{APP}\n"  # 이 문구와 앱 주소뿐
    for leaked in ("과제명", "문서", "시도", STAFF, "p-0123456789ab"):
        assert leaked not in mail["subject"] and leaked not in mail["body"]


async def test_admin_notification_goes_to_the_admin_inbox_and_address():
    kit = Kit()
    out = await kit.router.notify(admin_note())
    assert pairs(out) == [("admin", "sent", ""), QUEUED]
    await kit.drain()
    [mail] = kit.mail.sent
    assert mail["to"] == ADMIN_TO
    assert mail["subject"] == "[Research Studio] 오류 또는 건의 — 초안 화면"
    assert mail["body"].splitlines() == ["시험 내용", "", f"{APP}/admin"]
    assert [n.title for n in kit.admin_inbox.items(rules.ADMIN_BOX)] == [admin_note().title]
    assert kit.inbox.items(STAFF) == []  # 사용자 알림함에는 가지 않는다


async def test_admin_mail_without_recipient_is_skipped():
    kit = Kit(setup=rules.MailSetup(True, False, missing=("FEEDBACK_EMAIL_TO",)), admin_to=None)
    out = await kit.router.notify(admin_note())
    assert pairs(out) == [("admin", "sent", ""), ("mail", "skipped", "no_admin_address")]
    # 상태는 준비라는데 주소가 주소가 아니면(조립 실수) 보내지 않는다
    kit = Kit(admin_to="이름 <a@example.com>")
    assert pairs(await kit.router.notify(admin_note()))[1] == (
        "mail",
        "skipped",
        "no_admin_address",
    )


async def test_notify_returns_before_the_mail_server_answers():
    """메일 서버가 답하지 않아도, 받는 사람이 여럿이어도 `notify` 는 기다리지 않는다."""
    mail = HeldMail()
    kit = Kit(mail=mail, mail_concurrency=2)
    people = [f"staff-{n:012d}" for n in range(6)]
    for index, person in enumerate(people):
        kit.inbox.save_prefs(person, NotifyPrefs(email=f"fixture-not-a-person-{index}@korail.com"))
    for person in people:  # 서버는 아직 한 통도 받지 않았다
        out = await asyncio.wait_for(kit.router.notify(user_note(user=person)), timeout=1)
        assert pairs(out) == [("inapp", "sent", ""), QUEUED]
    assert mail.sent == [] and kit.router.pending == 6
    assert all(len(kit.inbox.items(person)) == 1 for person in people)  # 알림함에는 이미 있다
    await kit.settle()
    assert mail.active == 2  # 한꺼번에 보내는 수는 묶여 있다
    mail.release.set()
    assert await kit.drain() >= 1
    assert len(mail.sent) == 6 and mail.peak == 2 and kit.router.pending == 0


async def test_finished_deliveries_are_forgotten_without_draining():
    """API 는 `drain` 을 부르지 않는다 — 끝난 것은 스스로 지워져 쌓이지 않는다."""
    kit = Kit()
    for _ in range(3):
        kit.clock.tick(61)
        await kit.router.notify(admin_note())
    await kit.settle()
    assert len(kit.mail.sent) == 3 and kit.router.pending == 0 and kit.tasks.tasks == {}


async def test_admin_mail_is_throttled_per_sender_but_the_inbox_keeps_everything():
    kit = Kit()
    assert pairs(await kit.router.notify(admin_note()))[1] == QUEUED
    kit.clock.tick(59)
    assert pairs(await kit.router.notify(admin_note()))[1] == ("mail", "skipped", "throttled")
    other = admin_note(actor="staff-ffffffffffff")  # 다른 사람은 따로 센다
    assert pairs(await kit.router.notify(other))[1] == QUEUED
    kit.clock.tick(1)  # 60초
    assert pairs(await kit.router.notify(admin_note()))[1] == QUEUED
    await kit.drain()
    assert len(kit.mail.sent) == 3 and len(kit.admin_inbox.items(rules.ADMIN_BOX)) == 4


async def test_user_mail_is_throttled_per_recipient():
    kit = Kit()
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    first = await kit.router.notify(user_note())
    second = await kit.router.notify(user_note(kind="share"))
    assert pairs(first)[1] == QUEUED
    assert pairs(second)[1] == ("mail", "skipped", "throttled")
    await kit.drain()
    assert len(kit.inbox.items(STAFF)) == 2 and len(kit.mail.sent) == 1


async def test_failed_mail_is_recorded_and_retried_once(caplog):
    kit = Kit(mail=FakeMailSender(fail=["connect"]), retry_delay_seconds=30)
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    with caplog.at_level(logging.WARNING):
        out = await kit.router.notify(user_note())
        assert pairs(out) == [("inapp", "sent", ""), QUEUED]  # 실패는 요청에 돌아오지 않는다
        assert kit.tasks.submitted and kit.tasks.submitted[0].startswith("notify-mail-n-")
        await kit.drain()
    assert kit.slept == [30.0] and kit.mail.attempts == 2
    assert [m["to"] for m in kit.mail.sent] == [ADDRESS]  # 다시 보내 성공
    [failure] = kit.admin_inbox.recent()
    assert failure.model_dump() == {
        "at": T0.isoformat(),
        "audience": "user",
        "kind": "deadline",
        "error": "connect",
        "attempt": 1,
        "final": False,
    }
    assert ADDRESS not in caplog.text and STAFF not in caplog.text
    assert "notify.mail.failed kind=deadline audience=user error=connect attempt=1" in caplog.text


async def test_second_failure_is_only_recorded(caplog):
    kit = Kit(mail=FakeMailSender(fail=["timeout", "boom"]))
    with caplog.at_level(logging.WARNING):
        out = await kit.router.notify(admin_note())
        await kit.drain()
    assert pairs(out)[1] == QUEUED
    assert kit.mail.attempts == 2 and kit.mail.sent == []
    assert [(f.error, f.attempt, f.final) for f in kit.admin_inbox.recent()] == [
        ("other", 2, True),
        ("timeout", 1, False),
    ]
    assert kit.tasks.tasks == {}  # 세 번째는 없다
    for secret in (ADMIN_TO, "fixture-secret@example.com", "시험 내용"):
        assert secret not in caplog.text


async def test_unknown_outcome_is_recorded_and_never_retried():
    """기한을 넘겨 보냈는지 알 수 없는 메일은 다시 보내지 않는다 — 두 통보다 한 통 빠지는 쪽."""
    kit = Kit(mail=FakeMailSender(fail=["unknown"]))
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    await kit.router.notify(user_note())
    await kit.drain()
    assert kit.mail.attempts == 1 and kit.slept == []  # 다시 보내기를 기다리지도 않았다
    assert [(f.error, f.attempt, f.final) for f in kit.admin_inbox.recent()] == [
        ("unknown", 1, True)
    ]
    assert len(kit.inbox.items(STAFF)) == 1  # 알림함에는 남아 있다
    assert rules.retry_note(attempt=1, final=True) == "다시 보내지 않았습니다"


async def test_fan_out_with_one_id_still_retries_every_recipient():
    """같은 알림을 받는 사람만 바꿔 여러 명에게 보내도(번호가 같다) 저마다 보내고 다시 보낸다."""

    class FirstTryFails(FakeMailSender):
        """받는 사람마다 첫 시도만 실패한다(순서가 섞여도 같은 결과)."""

        def __init__(self):
            super().__init__()
            self.seen: set[str] = set()

        async def send(self, to, subject, body):
            if to not in self.seen:
                self.seen.add(to)
                self.fail.append("connect")
            await super().send(to, subject, body)

    people = [f"staff-{n:012d}" for n in range(3)]
    kit = Kit(mail=FirstTryFails())
    for index, person in enumerate(people):
        kit.inbox.save_prefs(person, NotifyPrefs(email=f"fixture-not-a-person-0{index}@korail.com"))
    base = user_note()
    for person in people:
        out = await kit.router.notify(base.model_copy(update={"user": person}))
        assert pairs(out)[1] == QUEUED
    assert len(kit.tasks.submitted) == 3 and len(set(kit.tasks.submitted)) == 3
    await kit.drain()
    assert kit.mail.attempts == 6
    assert sorted(m["to"] for m in kit.mail.sent) == sorted(
        f"fixture-not-a-person-0{index}@korail.com" for index in range(3)
    )


async def test_retry_is_dropped_when_another_mail_reached_the_same_person_meanwhile():
    """A 실패(0초) → B 성공(100초) → A 다시 보내기(120초)는 보내지 않는다 — 1분에 1통."""
    kit = Kit(mail=FakeMailSender(fail=["connect"]), retry_delay_seconds=120)
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    release = asyncio.Event()

    async def sleep(seconds):
        await release.wait()

    kit.router._sleep = sleep
    assert pairs(await kit.router.notify(user_note()))[1] == QUEUED
    await kit.settle()  # A 는 실패하고 다시 보내기를 기다린다
    assert kit.mail.attempts == 1 and kit.router.pending == 1
    kit.clock.tick(100)
    assert pairs(await kit.router.notify(user_note(kind="share")))[1] == QUEUED
    await kit.settle()
    assert len(kit.mail.sent) == 1  # B 는 갔다
    kit.clock.tick(20)
    release.set()
    await kit.drain()
    assert kit.mail.attempts == 2 and len(kit.mail.sent) == 1  # A 는 다시 보내지 않았다
    assert len(kit.inbox.items(STAFF)) == 2  # 알림함에는 둘 다 있다


async def test_a_sent_retry_counts_for_the_throttle():
    kit = Kit(mail=FakeMailSender(fail=["connect"]), retry_delay_seconds=120)
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    release = asyncio.Event()

    async def sleep(seconds):
        await release.wait()

    kit.router._sleep = sleep
    await kit.router.notify(user_note())
    await kit.settle()
    kit.clock.tick(120)
    release.set()
    await kit.drain()  # 다시 보내기 성공(120초)
    assert len(kit.mail.sent) == 1
    kit.clock.tick(30)
    assert pairs(await kit.router.notify(user_note()))[1] == ("mail", "skipped", "throttled")
    kit.clock.tick(30)
    assert pairs(await kit.router.notify(user_note()))[1] == QUEUED


async def test_retry_respects_a_later_opt_out():
    kit = Kit(mail=FakeMailSender(fail=["connect"]))
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    release = asyncio.Event()

    async def sleep(seconds):
        await release.wait()

    kit.router._sleep = sleep
    await kit.router.notify(user_note())
    await kit.settle()
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS, mail_off=True))  # 그 사이 받지 않기
    release.set()
    await kit.drain()
    assert kit.mail.attempts == 1 and kit.mail.sent == []


# ── 끝낼 때 ────────────────────────────────────────────────
async def test_close_waits_briefly_for_mail_in_flight():
    mail = HeldMail()
    kit = Kit(mail=mail)
    await kit.router.notify(admin_note())
    await kit.settle()
    assert mail.active == 1
    asyncio.get_running_loop().call_later(0.01, mail.release.set)  # 곧 서버가 답한다
    assert await kit.router.close(grace=1) == 0
    assert len(mail.sent) == 1 and kit.router.pending == 0
    assert kit.admin_inbox.recent() == []


async def test_close_cancels_what_is_left_and_records_it():
    """보내는 중인데 기한 안에 안 끝난 것, 다시 보내기를 기다리던 것 — 취소하고 기록에 남긴다."""
    mail = HeldMail(fail=["connect"])
    kit = Kit(mail=mail, mail_concurrency=1)
    waiting = asyncio.Event()

    async def sleep(seconds):
        await waiting.wait()  # 다시 보내기를 기다리는 중에 프로세스가 끝난다

    kit.router._sleep = sleep
    mail.release.set()
    await kit.router.notify(admin_note())  # ① 실패 → 다시 보내기 대기
    await kit.settle()
    mail.release.clear()
    await kit.router.notify(admin_note(actor="staff-ffffffffffff"))  # ② 보내는 중(서버 무응답)
    await kit.router.notify(admin_note(actor="guest-demo"))  # ③ 방금 맡김(차례 대기)
    assert kit.router.pending == 3
    assert await kit.router.close(grace=0.02) == 3
    assert kit.router.pending == 0 and kit.tasks.tasks == {} and mail.sent == []
    rows = sorted((f.error, f.attempt, f.final) for f in kit.admin_inbox.recent())
    assert rows == [
        ("cancelled", 1, True),  # ②
        ("cancelled", 1, True),  # ③
        ("cancelled", 2, True),  # ① 다시 보내기를 기다리다 끝남
        ("connect", 1, False),  # ① 첫 실패
    ]
    assert await kit.router.close() == 0  # 다시 불러도 된다


async def test_close_with_nothing_pending_is_instant():
    kit = Kit()
    assert await asyncio.wait_for(kit.router.close(), timeout=1) == 0


class Broken:
    """무엇을 불러도 예외를 내는 갈래."""

    ready = True

    def __getattr__(self, name):
        def boom(*args, **kwargs):
            raise OSError("disk full: /fixture/secret/path")

        return boom


async def test_notify_never_raises_when_adapters_fail(caplog):
    kit = Kit()
    kit.router.inbox = kit.router.admin_inbox = Broken()
    kit.router.prefs = Broken()
    with caplog.at_level(logging.WARNING):
        out = await kit.router.notify(user_note())
        admin = await kit.router.notify(admin_note())
        await kit.drain()
    assert pairs(out) == [("inapp", "failed", "store_failed"), ("mail", "skipped", "no_address")]
    # 관리자 알림함에 못 써도 메일은 간다
    assert pairs(admin) == [("admin", "failed", "store_failed"), QUEUED]
    assert len(kit.mail.sent) == 1
    assert "secret" not in caplog.text and "error=OSError" in caplog.text

    kit = Kit(mail=FakeMailSender(fail=["auth", "auth"]))
    kit.router.failures = Broken()  # 실패 기록을 못 써도 뒤의 일이 조용히 끝난다
    assert pairs(await kit.router.notify(admin_note()))[1] == QUEUED
    await kit.drain()
    assert kit.mail.attempts == 2 and kit.router.pending == 0

    kit = Kit()
    kit.router.tasks = Broken()  # 뒤에서 보내도록 맡기지 못한다
    out = await kit.router.notify(admin_note())
    assert pairs(out) == [("admin", "sent", ""), ("mail", "failed", "send_failed")]
    assert kit.router.pending == 0


async def test_notify_swallows_even_unexpected_errors(caplog):
    """갈래 밖에서 난 예외(시계 등)도 밖으로 내지 않는다 — 바깥 `try` 가 지킨다."""
    kit = Kit()

    def broken_clock():
        raise RuntimeError("fixture-secret 시계")

    kit.router.clock = broken_clock
    with caplog.at_level(logging.WARNING):
        out = await kit.router.notify(user_note())
    assert pairs(out) == [("inapp", "failed", "store_failed")]
    assert "notify.failed error=RuntimeError" in caplog.text and "fixture-secret" not in caplog.text
    assert kit.inbox.items(STAFF) == [] and kit.router.pending == 0


@pytest.mark.parametrize(
    "bad",
    [
        user_note(link="https://evil.example.com/x"),
        user_note(user="../../etc"),
        user_note(user=None),
        admin_note(user=STAFF),
        "알림이 아닌 값",
        None,
    ],
)
async def test_bad_notifications_are_refused_without_raising(bad):
    kit = Kit()
    out = await kit.router.notify(bad)
    assert [d.status for d in out] == ["failed"] and out[0].reason == "invalid"
    assert kit.router.pending == 0 and kit.admin_inbox.items(rules.ADMIN_BOX) == []


async def test_stored_notification_is_stamped_and_unread():
    kit = Kit()
    await kit.router.notify(user_note(read_at="2020-01-01T00:00:00+00:00", created_at=""))
    kit.clock.tick(5)
    await kit.router.notify(user_note(created_at="2026-12-01T00:00:00+00:00"))
    first, second = kit.inbox.items(STAFF)
    assert first.read_at is None and first.created_at == T0.isoformat()
    assert second.created_at == "2026-12-01T00:00:00+00:00"


async def test_inbox_keeps_only_the_recent_ones():
    kit = Kit(inbox_keep=10)
    for index in range(13):
        await kit.router.notify(user_note(title=f"알림 {index}"))
    titles = [n.title for n in kit.inbox.items(STAFF)]
    assert titles == [f"알림 {index}" for index in range(3, 13)]


async def test_router_gives_a_number_to_notifications_without_one():
    """만든 쪽이 비워 둔 번호는 라우터가 채운다 — 모델은 번호를 스스로 만들지 않는다(ADR 0139)."""
    kit = Kit()
    await kit.router.notify(user_note(id=""))
    await kit.router.notify(user_note(id=""))
    given = user_note()
    await kit.router.notify(given)
    first, second, third = (n.id for n in kit.inbox.items(STAFF))
    assert (
        all(rules.is_notification_id(i) for i in (first, second))
        and len({first, second, third}) == 3
    )
    assert given.id in (first, second, third)


async def test_a_letter_goes_to_staff_and_admin_with_the_fixed_text_only():
    """정해진 글로 나가는 알림(ADR 0147) — 알림의 제목·까닭은 메일에 없다."""
    kit = Kit()
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    link = "/trends/periodicals/weekly-20270104"
    over = {"title": "지어낸 소식 제목", "link": link, "letter": "periodical_unfinished"}
    await kit.router.notify(user_note(**over))
    await kit.router.notify(admin_note(**over, mail=None))
    await kit.drain()
    assert [m["to"] for m in kit.mail.sent] == [ADDRESS, ADMIN_TO]
    for mail in kit.mail.sent:
        subject, body = mail["subject"], mail["body"]
        assert (subject, body) == rules.letter_mail("periodical_unfinished", APP, link)
        assert "지어낸" not in subject + body


async def test_an_inbox_only_notice_sends_no_mail():
    kit = Kit()
    kit.inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    for note in (user_note(inbox_only=True), admin_note(inbox_only=True)):
        box, mail = await kit.router.notify(note)
        assert (box.status, mail.status, mail.reason) == ("sent", "skipped", "inbox_only")
    await kit.drain()
    assert kit.mail.sent == []
