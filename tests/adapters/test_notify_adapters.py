"""알림 갈래 어댑터 (ADR 0093) — 파일 구현과 메모리 구현이 같은 시험을 지난다(포트 적합성).

네트워크를 쓰지 않는다 — 메일은 가짜 SMTP 객체를 끼워 본다. 주소는 모두 지어낸 것.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import smtplib
import ssl
import stat

import pytest

from rra.adapters.fake.notify import (
    MemoryAdminInbox,
    MemoryInbox,
    MemoryJobState,
    MemoryMailSender,
)
from rra.adapters.notify import (
    FileAdminInbox,
    FileInbox,
    FileJobState,
    NoMailSender,
    NoNotifier,
    SmtpMailSender,
)
from rra.adapters.notify.mail import build_message
from rra.application.ports.notifier import (
    InboxPort,
    JobStatePort,
    MailFailureLogPort,
    MailSenderPort,
    MailSendError,
    NotifierPort,
    PrefsPort,
)
from rra.domain.models.notification import JobRun, MailFailure, Notification, NotifyPrefs
from rra.domain.rules.notify import ADMIN_BOX
from tests.ids import new_notification_id

STAFF = "staff-0123456789ab"
OTHER = "staff-ffffffffffff"
ADDRESS = "fixture-not-a-person-01@korail.com"
SENDER = "fixture-sender@example.com"
PASSWORD = "fixture-not-a-real-password"  # noqa: S105 — 시험용으로 지어낸 값


def note(title="알림", **over) -> Notification:
    base = dict(audience="user", user=STAFF, kind="deadline", title=title, link="/projects")
    return Notification(
        **{"id": new_notification_id(), **base, "created_at": "2026-12-19T00:00:00+00:00", **over}
    )


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@pytest.fixture(params=["file", "memory"])
def inbox(request, tmp_path):
    return FileInbox(tmp_path / "notifications") if request.param == "file" else MemoryInbox()


@pytest.fixture(params=["file", "memory"])
def admin_inbox(request, tmp_path):
    if request.param == "file":
        return FileAdminInbox(tmp_path / "notifications")
    return MemoryAdminInbox()


@pytest.fixture(params=["file", "memory"])
def job_state(request, tmp_path):
    if request.param == "file":
        return FileJobState(tmp_path / "notifications")
    return MemoryJobState()


# ── 포트 적합성 ────────────────────────────────────────────
PORTS = [
    (InboxPort, FileInbox),
    (PrefsPort, FileInbox),
    (InboxPort, MemoryInbox),
    (PrefsPort, MemoryInbox),
    (InboxPort, FileAdminInbox),
    (MailFailureLogPort, FileAdminInbox),
    (InboxPort, MemoryAdminInbox),
    (MailFailureLogPort, MemoryAdminInbox),
    (MailSenderPort, SmtpMailSender),
    (MailSenderPort, NoMailSender),
    (MailSenderPort, MemoryMailSender),
    (JobStatePort, FileJobState),
    (JobStatePort, MemoryJobState),
    (NotifierPort, NoNotifier),
]


@pytest.mark.parametrize(("port", "impl"), PORTS)
def test_signatures_match_the_port(port, impl):
    for name, member in vars(port).items():
        if name.startswith("_") or not inspect.isfunction(member):
            continue
        expected = list(inspect.signature(member).parameters)
        assert list(inspect.signature(getattr(impl, name)).parameters) == expected, name


def test_instances_satisfy_the_runtime_protocols(tmp_path):
    root = tmp_path / "n"
    assert isinstance(FileInbox(root), InboxPort) and isinstance(FileInbox(root), PrefsPort)
    assert isinstance(FileAdminInbox(root), MailFailureLogPort)
    assert isinstance(MemoryInbox(), InboxPort) and isinstance(MemoryAdminInbox(), InboxPort)
    assert isinstance(FileJobState(root), JobStatePort)
    assert isinstance(MemoryMailSender(), MailSenderPort)
    assert isinstance(NoMailSender(), MailSenderPort) and not NoMailSender().ready
    assert isinstance(NoNotifier(), NotifierPort)


# ── 알림함 ─────────────────────────────────────────────────
def test_inbox_add_list_and_trim(inbox):
    assert inbox.items(STAFF) == []
    for index in range(5):
        inbox.add(STAFF, note(f"알림 {index}"), keep=3)
    assert [n.title for n in inbox.items(STAFF)] == ["알림 2", "알림 3", "알림 4"]
    assert inbox.items(OTHER) == []  # 남의 알림함과 섞이지 않는다


def test_inbox_mark_read(inbox):
    a, b, c = note("a"), note("b"), note("c")
    for item in (a, b, c):
        inbox.add(STAFF, item, keep=10)
    inbox.add(OTHER, note("남의 것", user=OTHER), keep=10)
    at = "2026-12-19T01:00:00+00:00"
    assert inbox.mark_read(STAFF, [b.id, "n-0000000000000000"], at) == 1
    assert inbox.mark_read(STAFF, [b.id], at) == 0  # 이미 읽음
    assert [n.read for n in inbox.items(STAFF)] == [False, True, False]
    assert inbox.mark_read(STAFF, None, at) == 2
    assert all(n.read_at == at for n in inbox.items(STAFF))
    assert not inbox.items(OTHER)[0].read
    assert inbox.mark_read("staff-000000000000", None, at) == 0  # 없는 알림함


def test_prefs_round_trip(inbox):
    assert inbox.load_prefs(STAFF) == NotifyPrefs()
    inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS, mail_off=True))
    assert inbox.load_prefs(STAFF) == NotifyPrefs(email=ADDRESS, mail_off=True)
    assert inbox.load_prefs(OTHER) == NotifyPrefs()
    inbox.save_prefs(STAFF, NotifyPrefs())
    assert inbox.load_prefs(STAFF).email is None


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "admin", "..", "A", "staff-01/../x"])
def test_inbox_refuses_names_that_are_not_owner_keys(inbox, bad):
    with pytest.raises(ValueError):
        inbox.add(bad, note(), keep=10)
    with pytest.raises(ValueError):
        inbox.items(bad)
    with pytest.raises(ValueError):
        inbox.load_prefs(bad)
    with pytest.raises(ValueError):
        inbox.save_prefs(bad, NotifyPrefs())


def test_admin_inbox_is_one_box_with_a_failure_log(admin_inbox):
    admin = Notification(
        id=new_notification_id(), audience="admin", kind="feedback", title="건의", link="/admin"
    )
    admin_inbox.add(ADMIN_BOX, admin, keep=10)
    assert [n.title for n in admin_inbox.items(ADMIN_BOX)] == ["건의"]
    assert admin_inbox.mark_read(ADMIN_BOX, None, "2026-12-19T01:00:00+00:00") == 1
    for bad in (STAFF, "../admin", ""):
        with pytest.raises(ValueError):
            admin_inbox.items(bad)

    assert admin_inbox.count() == 0 and admin_inbox.recent() == []
    for index in range(4):
        failure = MailFailure(
            at=f"2026-12-19T00:00:0{index}+00:00", audience="user", kind="deadline", error="connect"
        )
        admin_inbox.record(failure, keep=3)
    assert admin_inbox.count() == 3
    assert [f.at[-7] for f in admin_inbox.recent(2)] == ["3", "2"]  # 최근 것이 앞


def test_job_state(job_state):
    assert job_state.load() == {}
    job_state.save("deadlines", JobRun(date="2026-12-19", status="ok"))
    job_state.save("shares", JobRun(date="2026-12-18", status="failed", error="OSError"))
    job_state.save("deadlines", JobRun(date="2026-12-20"))
    loaded = job_state.load()
    assert loaded["deadlines"].date == "2026-12-20" and loaded["shares"].status == "failed"


def test_job_state_claim_is_once_per_day(job_state):
    """오늘 돌리겠다고 먼저 적는 쪽만 True — 같은 날 두 번째는 False, 다음 날은 다시 True."""
    first = JobRun(date="2026-12-19", status="started")
    assert job_state.claim("deadlines", first) is True
    assert job_state.claim("deadlines", first) is False
    assert job_state.claim("deadlines", JobRun(date="2026-12-18", status="started")) is False
    assert job_state.load()["deadlines"].status == "started"
    job_state.save("deadlines", JobRun(date="2026-12-19", status="ok"))
    assert job_state.claim("deadlines", first) is False
    assert job_state.claim("deadlines", JobRun(date="2026-12-20", status="started")) is True
    assert job_state.claim("shares", first) is True  # 일마다 따로


# ── 파일 구현만의 것 ───────────────────────────────────────
def test_files_are_private(tmp_path):
    root = tmp_path / "notifications"
    inbox, admin = FileInbox(root), FileAdminInbox(root)
    inbox.add(STAFF, note(), keep=10)
    inbox.save_prefs(STAFF, NotifyPrefs(email=ADDRESS))
    admin.add(
        ADMIN_BOX,
        Notification(id=new_notification_id(), audience="admin", kind="system", title="안내"),
        keep=10,
    )
    admin.record(
        MailFailure(at="2026-12-19T00:00:00+00:00", audience="user", kind="share", error="tls"),
        keep=10,
    )
    FileJobState(root).save("deadlines", JobRun(date="2026-12-19"))
    assert mode(root) == 0o700 and mode(root / STAFF) == 0o700 and mode(root / "admin") == 0o700
    files = [p for p in root.rglob("*") if p.is_file()]
    assert {p.name for p in files} >= {
        "inbox.jsonl",
        "prefs.json",
        "mail_failures.jsonl",
        "jobs.json",
    }
    assert all(mode(p) == 0o600 for p in files), [(p.name, oct(mode(p))) for p in files]
    assert not list(root.rglob("*.tmp"))  # 임시 파일이 남지 않는다
    # 실패 기록·일 상태에는 주소가 없다
    for name in ("mail_failures.jsonl", "jobs.json"):
        assert "@" not in (root / name).read_text(encoding="utf-8")


def test_file_inbox_keeps_rows_it_cannot_read(tmp_path):
    """나중 버전이 쓴 모양(모르는 종류)·깨진 줄이 있어도 목록은 열린다. 모르는 줄은 남긴다."""
    root = tmp_path / "notifications"
    inbox = FileInbox(root)
    first = note("처음")
    inbox.add(STAFF, first, keep=10)
    path = root / STAFF / "inbox.jsonl"
    future = {**note("나중 버전").model_dump(mode="json"), "kind": "comment", "extra": 1}
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(future, ensure_ascii=False) + "\n")
        handle.write("{깨진 줄\n")
    assert [n.title for n in inbox.items(STAFF)] == ["처음"]
    inbox.add(STAFF, note("다음"), keep=10)
    assert inbox.mark_read(STAFF, None, "2026-12-19T02:00:00+00:00") == 3
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [r["title"] for r in rows] == ["처음", "나중 버전", "다음"]
    assert rows[1]["kind"] == "comment" and rows[1]["extra"] == 1

    (root / STAFF / "prefs.json").write_text("{깨진", encoding="utf-8")
    assert inbox.load_prefs(STAFF) == NotifyPrefs()
    (root / "jobs.json").write_text('{"a": {"date": 3}, "b": {"date": "2026-12-19"}}', "utf-8")
    assert list(FileJobState(root).load()) == ["b"]


# ── 메일 ───────────────────────────────────────────────────
class FakeSmtp:
    """smtplib.SMTP 흉내 — 부른 순서를 적는다."""

    log: list = []
    starttls_offered = True
    fail_at: dict = {}

    def __init__(self, host, port, timeout=None, context=None):
        self.kind = "ssl" if context is not None else "plain"
        self.tls = context is not None
        type(self).log.append((self.kind, host, port, timeout, context))
        self._step("connect")

    def _step(self, name):
        type(self).log.append(name)
        if name in type(self).fail_at:
            raise type(self).fail_at[name]

    def ehlo(self):
        self._step("ehlo")

    def has_extn(self, name):
        return name == "starttls" and type(self).starttls_offered

    def starttls(self, context=None):
        assert isinstance(context, ssl.SSLContext)
        type(self).log.append(("starttls", context.verify_mode, context.check_hostname))
        self._step("starttls")
        self.tls = True

    def login(self, user, password):
        assert self.tls, "암호화 전에 로그인하면 안 된다"
        type(self).log.append(("login", user, password))
        self._step("login")

    def send_message(self, message, from_addr=None, to_addrs=None):
        type(self).log.append(("send", message, from_addr, list(to_addrs)))
        self._step("send")
        return {}

    def quit(self):
        self._step("quit")

    def close(self):
        self._step("close")


@pytest.fixture
def smtp():
    FakeSmtp.log, FakeSmtp.starttls_offered, FakeSmtp.fail_at = [], True, {}
    return FakeSmtp


def sender(smtp, port=587, **over) -> SmtpMailSender:
    return SmtpMailSender(
        host="smtp.example.com",
        port=port,
        user="fixture-user",
        password=PASSWORD,
        sender=SENDER,
        smtp_factory=smtp,
        smtp_ssl_factory=smtp,
        **{"timeout": 3, **over},
    )


async def test_starttls_then_login_then_one_recipient(smtp):
    await sender(smtp).send(ADDRESS, "[Research Studio] 확인할 것이 있습니다", "본문\n")
    log = smtp.log
    assert log[0] == ("plain", "smtp.example.com", 587, 3.0, None)
    names = [step if isinstance(step, str) else step[0] for step in log]
    steps = ["connect", "ehlo", "starttls", "starttls", "ehlo", "login", "login", "send", "send"]
    assert names == ["plain", *steps, "quit"]
    _, verify, check_hostname = log[3]
    assert verify == ssl.CERT_REQUIRED and check_hostname is True  # 인증서 검증 켬
    _, message, from_addr, to_addrs = next(s for s in log if s[0] == "send")
    assert from_addr == SENDER and to_addrs == [ADDRESS]
    assert message["To"] == ADDRESS and message["From"] == SENDER
    assert message["Subject"] == "[Research Studio] 확인할 것이 있습니다"
    assert message.get_content_type() == "text/plain" and message.get_content() == "본문\n"
    assert message["Cc"] is None and message["Bcc"] is None
    # 날짜와 Message-ID — 도메인은 보내는 주소의 것(서버 이름·계정이 아니다)
    assert message["Date"] and message["Message-ID"].endswith("@example.com>")
    assert "smtp.example.com" not in message.as_string()
    other = build_message(SENDER, ADDRESS, "제목", "본문")
    assert other["Message-ID"] != message["Message-ID"]


async def test_port_465_is_tls_from_the_start(smtp):
    await sender(smtp, port=465).send(ADDRESS, "제목", "본문")
    kind, host, port, timeout, context = smtp.log[0]
    assert (kind, port, timeout) == ("ssl", 465, 3.0) and isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    names = [step if isinstance(step, str) else step[0] for step in smtp.log]
    assert "starttls" not in names and names.index("login") < names.index("send")


async def test_plaintext_server_is_refused_before_login(smtp, caplog):
    smtp.starttls_offered = False
    with caplog.at_level(logging.WARNING), pytest.raises(MailSendError) as caught:
        await sender(smtp).send(ADDRESS, "제목", "본문")
    assert caught.value.kind == "tls"
    names = [step if isinstance(step, str) else step[0] for step in smtp.log]
    assert "login" not in names and "send" not in names and "quit" in names
    assert "notify.mail.send_failed error=tls" in caplog.text


@pytest.mark.parametrize(
    ("step", "error", "kind"),
    [
        ("connect", ConnectionRefusedError("fixture-user@smtp.example.com"), "connect"),
        ("connect", TimeoutError("timed out"), "timeout"),
        ("starttls", ssl.SSLError("certificate verify failed"), "tls"),
        # 서버가 STARTTLS 를 거절 — 연결 오류가 아니라 암호화 실패다
        ("starttls", smtplib.SMTPResponseException(454, b"TLS not available"), "tls"),
        ("starttls", smtplib.SMTPNotSupportedError("no starttls"), "tls"),
        ("login", smtplib.SMTPAuthenticationError(535, b"bad fixture-user"), "auth"),
        ("login", smtplib.SMTPServerDisconnected("closed"), "connect"),
        ("login", RuntimeError(f"{ADDRESS} {PASSWORD}"), "other"),
        # 본문을 보내기 시작한 뒤 — 서버가 분명히 거절한 것만 실패로 안다
        ("send", smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"no")}), "rejected"),
        ("send", smtplib.SMTPDataError(554, b"refused"), "rejected"),
        # 끊기거나 응답이 없으면 받았는지 알 수 없다(다시 보내지 않게 unknown)
        ("send", smtplib.SMTPServerDisconnected("closed"), "unknown"),
        ("send", TimeoutError("timed out"), "unknown"),
        ("send", RuntimeError(f"{ADDRESS} {PASSWORD}"), "unknown"),
    ],
)
async def test_errors_become_kinds_and_nothing_else_is_logged(smtp, caplog, step, error, kind):
    smtp.fail_at = {step: error}
    with caplog.at_level(logging.DEBUG), pytest.raises(MailSendError) as caught:
        await sender(smtp).send(ADDRESS, "지어낸 제목", "지어낸 본문")
    assert caught.value.kind == kind and caught.value.__cause__ is None
    assert str(caught.value) == kind  # 예외 문구에도 종류만
    for secret in (ADDRESS, SENDER, PASSWORD, "fixture-user", "smtp.example.com", "지어낸"):
        assert secret not in caplog.text
    assert f"error={kind}" in caplog.text


async def test_whole_send_is_time_limited(smtp):
    import threading

    release = threading.Event()

    class Stuck(FakeSmtp):
        def login(self, user, password):
            release.wait(5)

    mail = sender(Stuck, timeout=0.05)
    with pytest.raises(MailSendError) as caught:
        await mail.send(ADDRESS, "제목", "본문")
    assert caught.value.kind == "timeout"
    # 실패로 답한 뒤에 서버가 풀려도 뒤늦게 보내지 않는다(다시 보내기와 겹쳐 두 통이 되지 않게)
    release.set()
    for _ in range(50):
        if "quit" in Stuck.log:
            break
        await asyncio.sleep(0.01)
    assert "quit" in Stuck.log
    assert not [step for step in Stuck.log if isinstance(step, tuple) and step[0] == "send"]


async def test_giving_up_after_sending_began_is_unknown_not_timeout(smtp, caplog):
    """본문을 보내기 시작한 뒤 기한을 넘기면 서버가 받았는지 알 수 없다 — `unknown`.
    (부르는 쪽은 이 메일을 다시 보내지 않는다: 뒤늦게 가도 두 통이 되지 않는다.)"""
    import threading

    release = threading.Event()

    class StuckSending(FakeSmtp):
        def send_message(self, message, from_addr=None, to_addrs=None):
            type(self).log.append(("send", message, from_addr, list(to_addrs)))
            release.wait(5)  # 서버가 답하지 않는다
            return {}

    with caplog.at_level(logging.WARNING), pytest.raises(MailSendError) as caught:
        await sender(StuckSending, timeout=0.05).send(ADDRESS, "제목", "본문")
    release.set()
    assert caught.value.kind == "unknown"
    assert "notify.mail.send_failed error=unknown" in caplog.text


async def test_cancelled_before_sending_never_sends(smtp, caplog):
    """기다리던 쪽이 취소돼도(프로세스 종료) 포기 표시가 남아, 아직 보내기 전이면 보내지 않는다."""
    import threading

    release, reached = threading.Event(), threading.Event()

    class Stuck(FakeSmtp):
        def login(self, user, password):
            reached.set()
            release.wait(5)

    task = asyncio.ensure_future(sender(Stuck, timeout=5).send(ADDRESS, "제목", "본문"))
    await asyncio.to_thread(reached.wait, 2)
    with caplog.at_level(logging.WARNING):
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    release.set()
    for _ in range(100):
        if "quit" in Stuck.log:
            break
        await asyncio.sleep(0.01)
    assert "quit" in Stuck.log
    assert not [step for step in Stuck.log if isinstance(step, tuple) and step[0] == "send"]
    assert "notify.mail.send_cancelled sending=False" in caplog.text
    assert ADDRESS not in caplog.text


async def test_slow_steps_that_add_up_past_the_limit_do_not_send(smtp):
    """단계 하나하나는 제한 안이어도 합이 전체 제한을 넘으면 보내지 않고 실패로 답한다."""
    import time

    class Slow(FakeSmtp):
        def _step(self, name):
            super()._step(name)
            if name != "quit":
                time.sleep(0.04)

    with pytest.raises(MailSendError) as caught:
        await sender(Slow, timeout=0.05).send(ADDRESS, "제목", "본문")  # 전체 제한 0.1초
    assert caught.value.kind == "timeout"
    await asyncio.sleep(0.05)
    assert not [step for step in Slow.log if isinstance(step, tuple) and step[0] == "send"]


@pytest.mark.parametrize(
    ("to", "subject"),
    [
        (f"{ADDRESS}\nBcc: other@example.com", "제목"),
        (f"{ADDRESS}, other@example.com", "제목"),
        (f"시험 <{ADDRESS}>", "제목"),
        (f"{ADDRESS} other@example.com", "제목"),
        ("", "제목"),
        (ADDRESS, "제목\r\nBcc: other@example.com"),
        (ADDRESS, "제목\nX-Extra: 1"),
    ],
)
async def test_header_injection_is_refused_before_connecting(smtp, to, subject):
    with pytest.raises(MailSendError) as caught:
        await sender(smtp).send(to, subject, "본문")
    assert caught.value.kind == "rejected" and smtp.log == []
    with pytest.raises(MailSendError):
        build_message(SENDER, to, subject, "본문")


def test_sender_repr_shows_no_values(smtp):
    text = repr(sender(smtp)) + str(sender(smtp))
    for secret in (PASSWORD, SENDER, "fixture-user", "smtp.example.com"):
        assert secret not in text


async def test_memory_sender_records_and_no_notifier_does_nothing():
    mail = MemoryMailSender()
    await mail.send(ADDRESS, "제목", "본문")
    assert mail.sent == [{"to": ADDRESS, "subject": "제목", "body": "본문"}]
    with pytest.raises(MailSendError):
        await MemoryMailSender(ready=False).send(ADDRESS, "제목", "본문")
    with pytest.raises(MailSendError):
        await NoMailSender().send(ADDRESS, "제목", "본문")
    assert await NoNotifier().notify(note()) == [] and NoNotifier.mail_ready is False
