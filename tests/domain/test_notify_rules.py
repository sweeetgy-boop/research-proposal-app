"""알림 규칙 (ADR 0093) — 주소·메일 문구·갈래·묶음 제한·경로·권한·하루 한 번 할 일.

시험에 쓰는 주소는 모두 지어낸 것이다(실제일 수 없는 꼴).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest
from pydantic import ValidationError

from rra.domain.models.notification import (
    MAX_MAIL_LINE,
    MAX_MAIL_LINES,
    MAX_MAIL_SUBJECT,
    MAX_TITLE,
    MailNote,
    Notification,
    NotifyPrefs,
)
from rra.domain.models.principal import Principal
from rra.domain.rules import notify as rules
from tests.ids import new_notification_id

GOOD = "fixture-not-a-person-01@korail.com"
STAFF = "staff-0123456789ab"
READY = rules.MailSetup(ready=True, admin_ready=True)
NOT_READY = rules.MailSetup(ready=False, admin_ready=False, missing=rules.MAIL_SETTING_NAMES)


def user_note(**over) -> Notification:
    base = dict(audience="user", user=STAFF, kind="deadline", title="확인", link="/projects")
    return Notification(**{"id": new_notification_id(), **base, **over})


# ── 주소 ───────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("raw", "normalized"),
    [
        (GOOD, GOOD),
        ("Fixture-Not-A-Person-01@KORAIL.COM", GOOD),  # 대소문자 → 소문자
        (f"  {GOOD}  ", GOOD),  # 앞뒤 빈칸(치다가 들어간 것)은 뗀다
        ("a@korail.com", "a@korail.com"),
        ("fixture.name_02@korail.com", "fixture.name_02@korail.com"),
    ],
)
def test_work_mail_is_accepted_and_normalized(raw, normalized):
    assert rules.is_work_mail(raw)
    assert rules.normalize_work_mail(raw) == normalized


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "korail.com",
        "@korail.com",
        "fixture@example.com",
        "fixture@x.korail.com",  # 하위 도메인
        "fixture@korail.com.evil.kr",  # 뒤에 붙인 도메인
        "fixture@korail.com.",
        "fixture@korailxcom",
        "fixture@notkorail.com",
        f"{GOOD}\n",  # 끝 줄바꿈 — 지우고 받지 않는다
        f"{GOOD}\r\nBcc: other@example.com",
        f"\n{GOOD}",
        f"{GOOD}\t",
        f"{GOOD}, second-fixture@korail.com",  # 여러 주소
        f"{GOOD};second-fixture@korail.com",
        f"{GOOD} second-fixture@korail.com",
        f"시험 <{GOOD}>",  # 표시 이름
        f"<{GOOD}>",
        "fix ture@korail.com",
        "fixture..two@korail.com",
        ".fixture@korail.com",
        "fixture.@korail.com",
        "fixture@@korail.com",
        "fixture+tag@korail.com",
        "fixture\u200b@korail.com",  # 보이지 않는 글자
        "fixture@\u212aorail.com",  # 소문자로 바꾸면 k 가 되는 기호(K 꼴)
        "fıxture@korail.com",  # 영문자가 아닌 글자
        "a" * 200 + "@korail.com",
        None,
        123,
    ],
)
def test_everything_else_is_refused(raw):
    assert not rules.is_work_mail(raw)
    assert rules.normalize_work_mail(raw) is None


def test_server_addresses_are_single_plain_addresses():
    assert rules.is_mail_address("fixture-admin@example.com")
    assert rules.is_mail_address(GOOD)
    for bad in (
        "",
        "example.com",
        "a@b",
        "a@example.com, b@example.com",
        "이름 <a@example.com>",
        "a@example.com\nBcc: b@example.com",
        "a b@example.com",
        None,
    ):
        assert not rules.is_mail_address(bad), bad


# ── 메일 문구 ──────────────────────────────────────────────
def test_user_mail_is_a_fixed_sentence_and_the_app_address_only():
    subject, body = rules.user_mail("https://studio.example.com")
    assert subject == "[Research Studio] 확인할 것이 있습니다"
    # 본문은 이 문구와 앱 주소**뿐**이다 — 받지 않는 방법 같은 안내 줄도 넣지 않는다
    assert body == "확인할 것이 있습니다.\n\nhttps://studio.example.com\n"
    assert "알림 설정" not in body and "받지 않" not in body
    # 앱 주소가 없으면(설정 전) 주소 줄만 빠진다
    assert rules.user_mail("")[1].splitlines()[0] == "확인할 것이 있습니다."
    assert "http" not in rules.user_mail("")[1]


def test_user_mail_cannot_carry_the_notification():
    """`user_mail` 은 알림을 받지 않는다 — 알림 제목을 무엇으로 주든 메일 문구는 같다."""
    import inspect

    assert list(inspect.signature(rules.user_mail).parameters) == ["app_url"]
    plain = rules.user_mail("https://studio.example.com")
    titles = ("지어낸 과제명 시험 제목", "시험 문서 본문 한 줄", "Subject: x\r\nBcc: y@example.com")
    for title in titles:
        note = user_note(title=title)
        assert rules.user_mail("https://studio.example.com") == plain
        assert note.title not in plain[0] and note.title not in plain[1]


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://studio.example.com/path?title=과제명",
        "https://studio.example.com\nBcc: x@example.com",
        "javascript:alert(1)",
        "studio.example.com",
        "https://studio.example.com 과제명",
        None,
    ],
)
def test_app_address_is_origin_only(bad_url):
    assert rules.clean_app_url(bad_url) == ""
    assert rules.user_mail(bad_url if isinstance(bad_url, str) else "")[1].count("http") == 0


def test_app_address_drops_the_trailing_slash():
    assert rules.clean_app_url("https://studio.example.com/") == "https://studio.example.com"
    assert rules.clean_app_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"


def test_admin_mail_strips_header_injection():
    note = MailNote(
        subject="오류 또는 건의 — 초안 화면\r\nBcc: other@example.com\x00",
        lines=["첫 줄\r\nSubject: 바꿔치기", "둘째 줄\x07\x1b[31m", ""],
    )
    subject, body = rules.admin_mail(note, "https://studio.example.com")
    assert "\r" not in subject and "\n" not in subject and "\x00" not in subject
    assert subject.startswith("[Research Studio] 오류 또는 건의 — 초안 화면")
    lines = body.splitlines()
    assert lines[0] == "첫 줄 Subject: 바꿔치기"  # 한 줄로 — 헤더가 되지 못한다
    assert lines[1] == "둘째 줄 [31m" and "\x07" not in body and "\x1b" not in body
    assert lines[-1] == "https://studio.example.com/admin"


def test_admin_mail_limits_and_defaults():
    long = MailNote(subject="가" * 500, lines=["나" * 2000] * 100)
    subject, body = rules.admin_mail(long)
    assert len(subject) <= MAX_MAIL_SUBJECT and subject.startswith("[Research Studio] ")
    lines = body.splitlines()
    assert len(lines) == MAX_MAIL_LINES and all(len(line) <= MAX_MAIL_LINE for line in lines)
    # 이미 꼬리표가 있으면 두 번 붙이지 않는다
    tagged = rules.admin_mail(MailNote(subject="[Research Studio] 오류 또는 건의"))[0]
    assert tagged == "[Research Studio] 오류 또는 건의"
    assert rules.admin_mail(None) == ("[Research Studio] 관리자 알림", "확인할 것이 있습니다.\n")


# ── 메일 설정 ──────────────────────────────────────────────
FULL = dict(
    host="smtp.example.com",
    port=587,
    user="fixture-user",
    has_password=True,
    sender="fixture-sender@example.com",
    admin_to="fixture-admin@example.com",
)


def test_mail_setup_names_what_is_missing_without_values():
    assert rules.mail_setup(**FULL) == rules.MailSetup(True, True)
    empty = rules.mail_setup(
        host=None, port=None, user="", has_password=False, sender=" ", admin_to=None
    )
    assert not empty.ready and not empty.admin_ready
    assert rules.missing_mail_settings(empty) == list(rules.MAIL_SETTING_NAMES)
    # 관리자 주소만 없으면 직원 알림 메일은 간다
    no_admin = rules.mail_setup(**{**FULL, "admin_to": None})
    assert no_admin.ready and not no_admin.admin_ready
    assert rules.missing_mail_settings(no_admin) == ["FEEDBACK_EMAIL_TO"]
    # 값은 있으나 꼴이 틀린 것 — 이름만
    bad = rules.mail_setup(**{**FULL, "port": 70000, "sender": "이름 <a@example.com>"})
    assert not bad.ready and bad.invalid == ("SMTP_PORT", "SMTP_FROM") and bad.missing == ()
    assert rules.missing_mail_settings(bad) == ["SMTP_PORT", "SMTP_FROM"]
    for value in vars(bad).values():
        assert "example.com" not in repr(value)  # 값은 어디에도 담기지 않는다


# ── 묶음 제한 ──────────────────────────────────────────────
def test_throttle_boundary_is_sixty_seconds():
    sent = datetime(2026, 12, 19, 9, 0, 0)
    assert rules.throttled(sent, sent + timedelta(seconds=59))
    assert rules.throttled(sent, sent + timedelta(seconds=59, milliseconds=999))
    assert not rules.throttled(sent, sent + timedelta(seconds=60))
    assert not rules.throttled(None, sent)
    assert not rules.throttled(sent, sent, per_seconds=0)  # 0 = 제한 없음
    assert rules.throttled(sent, sent + timedelta(seconds=10), per_seconds=11)


def test_throttle_is_counted_per_recipient_or_sender():
    assert rules.throttle_key(user_note()) == f"user:{STAFF}"
    admin = Notification(
        id=new_notification_id(),
        audience="admin",
        kind="feedback",
        title="건의",
        actor="guest-demo",
    )
    assert rules.throttle_key(admin) == "admin:guest-demo"
    assert rules.throttle_key(admin.model_copy(update={"actor": None})) == "admin:-"


# ── 갈래 ───────────────────────────────────────────────────
def test_user_mail_route():
    prefs = NotifyPrefs(email=GOOD)
    assert rules.mail_route(user_note(), prefs, READY) == rules.MailDecision(True, "", GOOD)
    assert rules.mail_route(user_note(), prefs, NOT_READY).reason == "mail_not_ready"
    assert rules.mail_route(user_note(), NotifyPrefs(), READY).reason == "no_address"
    assert rules.mail_route(user_note(), None, READY).reason == "no_address"
    off = NotifyPrefs(email=GOOD, mail_off=True)
    assert rules.mail_route(user_note(), off, READY).reason == "mail_off"
    assert rules.mail_route(user_note(), prefs, READY, is_throttled=True).reason == "throttled"
    # 공용 계정·관리자(local)의 알림함에는 메일이 가지 않는다 — 주소가 저장돼 있어도
    for key in ("guest-demo", "local"):
        assert rules.mail_route(user_note(user=key), prefs, READY).reason == "not_staff"
    # 저장된 주소가 사내 업무메일이 아니면(파일을 손으로 고친 경우) 보내지 않는다
    outside = NotifyPrefs(email="fixture@example.com")
    assert rules.mail_route(user_note(), outside, READY).reason == "no_address"
    for decision in (
        rules.mail_route(user_note(), NotifyPrefs(), READY),
        rules.mail_route(user_note(), prefs, NOT_READY),
    ):
        assert not decision.send and decision.to is None


def test_admin_mail_route():
    admin = Notification(
        id=new_notification_id(), audience="admin", kind="feedback", title="건의", actor=STAFF
    )
    assert rules.mail_route(admin, None, READY) == rules.MailDecision(True)
    assert rules.mail_route(admin, None, NOT_READY).reason == "mail_not_ready"
    only_smtp = rules.MailSetup(ready=True, admin_ready=False, missing=("FEEDBACK_EMAIL_TO",))
    assert rules.mail_route(admin, None, only_smtp).reason == "no_admin_address"
    assert rules.mail_route(admin, None, READY, is_throttled=True).reason == "throttled"


# ── 경로·알림의 꼴 ─────────────────────────────────────────
@pytest.mark.parametrize(
    "link",
    ["/", "/projects", "/projects/p-0123456789ab", "/admin?tab=feedback", "/runs/r1#s2"],
)
def test_links_inside_the_app(link):
    assert rules.safe_link(link) == link


@pytest.mark.parametrize(
    "link",
    [
        "",
        "projects",
        "//evil.example.com/x",
        "/\\evil.example.com",
        "https://evil.example.com",
        "javascript:alert(1)",
        "/projects/../../admin",
        "/a b",
        "/a\nb",
        "/" + "a" * 400,
        None,
    ],
)
def test_links_outside_are_refused(link):
    assert rules.safe_link(link) is None


def test_notification_shape_problems():
    assert rules.problem(user_note()) is None
    assert rules.problem(user_note(link="https://evil.example.com")) == "link"
    assert rules.problem(user_note(user="../etc")) == "user"
    assert rules.problem(user_note(user=None)) == "user"
    # 관리자 알림함 이름은 사용자 키가 아니다
    assert rules.problem(user_note(user="admin")) == "user"
    assert rules.problem(user_note(title="  \n ")) == "title"
    assert rules.problem(user_note(id="../x")) == "id"
    assert rules.problem(user_note(actor="A B")) == "actor"
    admin = Notification(id=new_notification_id(), audience="admin", kind="system", title="안내")
    assert rules.problem(admin) is None
    assert rules.problem(admin.model_copy(update={"user": STAFF})) == "user"


def test_title_is_one_line_and_capped():
    note = user_note(title="첫 줄\r\n둘째 줄\x00\t끝" + "가" * 500)
    assert "\n" not in note.title and "\x00" not in note.title
    assert note.title.startswith("첫 줄 둘째 줄 끝") and len(note.title) == MAX_TITLE
    with pytest.raises(ValidationError):
        user_note(kind="sms")  # 문자 알림 같은 종류는 없다
    with pytest.raises(ValidationError):
        user_note(audience="everyone")


def test_ids_and_keys():
    note = user_note()
    assert rules.is_notification_id(note.id) and note.id != user_note().id
    assert rules.is_user_key("staff-0123456789ab") and rules.is_user_key("local")
    for bad in ("", "admin", "../x", "A", "a/b", "a" * 33, None):
        assert not rules.is_user_key(bad)
    assert rules.is_staff_key(STAFF)
    assert not rules.is_staff_key("guest-demo") and not rules.is_staff_key("local")


# ── 알림함 ─────────────────────────────────────────────────
def test_trim_keeps_the_most_recent():
    assert rules.trim([1, 2, 3, 4, 5], 3) == [3, 4, 5]
    assert rules.trim([1, 2], 3) == [1, 2]
    assert rules.trim([1, 2], 0) == []
    items = [user_note(), user_note(read_at="2026-12-19T00:00:00+00:00")]
    assert rules.unread_count(items) == 1


# ── 권한 ───────────────────────────────────────────────────
def test_permissions():
    staff = Principal(kind="staff", id="staff:0123456789ab")
    guest = Principal(kind="guest", id="guest:demo")
    admin = Principal(kind="admin", id="admin:local")
    assert rules.may_open_inbox(STAFF, STAFF)
    assert not rules.may_open_inbox(STAFF, "staff-ffffffffffff")
    assert not rules.may_open_inbox("local", STAFF)  # 관리자도 남의 알림함은 열지 않는다
    assert not rules.may_open_inbox(STAFF, rules.ADMIN_BOX)
    assert rules.may_open_admin(admin)
    assert not rules.may_open_admin(staff) and not rules.may_open_admin(guest)
    assert not rules.may_open_admin(None)
    assert rules.may_set_address(staff)
    assert not rules.may_set_address(guest) and not rules.may_set_address(admin)


# ── 하루 한 번 할 일 ───────────────────────────────────────
CLOCKS = dict(run_at=time(8, 0), quiet_from=time(2, 30), quiet_to=time(3, 30))


def test_daily_job_runs_once_after_the_set_time():
    today = date(2026, 12, 19)
    assert not rules.job_due(None, datetime(2026, 12, 19, 7, 59), **CLOCKS)  # 시각 전
    assert rules.job_due(None, datetime(2026, 12, 19, 8, 0), **CLOCKS)
    assert rules.job_due(date(2026, 12, 18), datetime(2026, 12, 19, 23, 50), **CLOCKS)
    assert not rules.job_due(today, datetime(2026, 12, 19, 9, 0), **CLOCKS)  # 오늘 이미 돎
    assert not rules.job_due(date(2026, 12, 20), datetime(2026, 12, 19, 9, 0), **CLOCKS)


def test_daily_job_skips_the_backup_window():
    early = dict(run_at=time(0, 0), quiet_from=time(2, 30), quiet_to=time(3, 30))
    assert rules.job_due(None, datetime(2026, 12, 19, 2, 29), **early)
    for clock in ((2, 30), (3, 0), (3, 30)):
        assert not rules.job_due(None, datetime(2026, 12, 19, *clock), **early)
    assert rules.job_due(None, datetime(2026, 12, 19, 3, 31), **early)
    # 자정을 넘는 구간
    assert rules.in_quiet(time(23, 50), time(23, 30), time(0, 30))
    assert rules.in_quiet(time(0, 10), time(23, 30), time(0, 30))
    assert not rules.in_quiet(time(12, 0), time(23, 30), time(0, 30))


def test_settings_shape():
    cfg = rules.NotifySettings()
    assert cfg.enabled and cfg.throttle_seconds == 60 and cfg.inbox_keep == 200
    assert rules.parse_clock(cfg.daily.run_at) == time(8, 0)
    with pytest.raises(ValidationError):
        rules.NotifySettings(daily={"run_at": "8시"})
    with pytest.raises(ValidationError):
        rules.NotifySettings(sms=True)  # 모르는 키 — 문자 알림 같은 것은 없다
    with pytest.raises(ValidationError):
        rules.NotifySettings(daily={"collect": True})
    assert rules.is_job_name("deadlines") and not rules.is_job_name("Deadlines-1")
    assert rules.kind_label("deadline") == "기한" and rules.kind_label("x") == "알림"
    assert rules.mail_error_label("auth") and rules.mail_error_label("zzz") == "알 수 없는 오류"
    # 메일 오류 종류마다 화면 이름이 있다(코드가 화면에 나가지 않게)
    from typing import get_args

    from rra.domain.models.notification import MailError

    assert set(get_args(MailError)) == set(rules.MAIL_ERROR_LABELS)
    assert rules.NO_RETRY_ERRORS == {"unknown", "cancelled"}
    assert rules.retry_note(attempt=1, final=False) == "잠시 뒤 한 번 다시 보냅니다"
    assert rules.retry_note(attempt=2, final=True) == "다시 보냈으나 실패했습니다"
    assert rules.retry_note(attempt=1, final=True) == "다시 보내지 않았습니다"
    assert cfg.mail_concurrency == 2 and cfg.shutdown_grace_seconds == 5.0
    assert cfg.daily.job_timeout_minutes == 10


# ── 정해진 글로 나가는 알림 (ADR 0147) ─────────────────────
def test_a_letter_is_one_fixed_sentence_and_the_screen_address():
    from typing import get_args

    from rra.domain.models.notification import Letter

    assert set(rules.LETTER_TEXT) == set(get_args(Letter)) - {""}
    for letter, text in rules.LETTER_TEXT.items():
        subject, body = rules.letter_mail(letter, "https://studio.example.com", "/trends/x")
        assert subject == f"[Research Studio] {text}"
        assert body == f"{text}\n\nhttps://studio.example.com/trends/x\n"
        for link in ("//evil.example.com", "https://evil.example.com", ""):
            assert "http" not in rules.letter_mail(letter, "https://studio.example.com", link)[1]


def test_a_letter_is_not_written_into_the_inbox():
    """옛 코드는 모르는 칸이 든 알림을 읽지 못한다 — 알림함의 꼴을 바꾸지 않는다."""
    note = Notification(
        id=new_notification_id(), audience="user", user=STAFF, kind="system", title="글",
        letter="periodical_ready", inbox_only=True,
    )  # fmt: skip
    assert not {"letter", "inbox_only"} & set(note.model_dump(mode="json"))
