"""알림함 읽기·알림 설정·관리자 요약 (ADR 0093). 주소는 지어낸 것."""

from __future__ import annotations

import pytest

from rra.adapters.fake.notify import MemoryAdminInbox, MemoryInbox
from rra.application.services.notification_center import (
    AddressNotAllowed,
    AdminDesk,
    NotificationCenter,
    NotWorkMail,
)
from rra.domain.models.notification import MailFailure, Notification, NotifyPrefs
from rra.domain.models.principal import Principal
from rra.domain.rules import notify as rules
from tests.ids import new_notification_id

ME, OTHER = "staff-0123456789ab", "staff-ffffffffffff"
STAFF = Principal(kind="staff", id="staff:0123456789ab")
GUEST = Principal(kind="guest", id="guest:demo")
ADMIN = Principal(kind="admin", id="admin:local")
ADDRESS = "fixture-not-a-person-01@korail.com"
AT = "2026-12-19T03:00:00+00:00"


def make(setup=None, ready=False):
    inbox, admin = MemoryInbox(), MemoryAdminInbox()
    setup = setup or rules.MailSetup(False, False, missing=rules.MAIL_SETTING_NAMES)
    center = NotificationCenter(
        inbox=inbox,
        prefs=inbox,
        admin_inbox=admin,
        failures=admin,
        setup=setup,
        mail_ready=lambda: ready,
        clock=lambda: AT,
    )
    return center, inbox, admin


def note(title, user=ME) -> Notification:
    return Notification(
        id=new_notification_id(),
        audience="user",
        user=user,
        kind="share",
        title=title,
        link="/projects",
    )


def test_inbox_is_newest_first_with_unread_count():
    center, inbox, _ = make()
    notes = [note(f"알림 {i}") for i in range(4)]
    for item in notes:
        inbox.add(ME, item, keep=50)
    view = center.my_inbox(ME, limit=3)
    assert [n.title for n in view.items] == ["알림 3", "알림 2", "알림 1"]
    assert (view.unread, view.total) == (4, 4)
    assert center.mark_read(ME, notes[3].id)
    assert center.my_inbox(ME).unread == 3
    assert center.my_inbox(ME).items[0].read_at == AT
    assert center.mark_all_read(ME) == 3 and center.my_inbox(ME).unread == 0


def test_another_persons_notification_is_not_found():
    center, inbox, _ = make()
    mine, theirs = note("내 것"), note("남의 것", user=OTHER)
    inbox.add(ME, mine, keep=50)
    inbox.add(OTHER, theirs, keep=50)
    assert not center.mark_read(ME, theirs.id)
    assert not center.mark_read(ME, "n-0000000000000000")
    assert not center.mark_read(ME, "../x") and not center.mark_read("../x", mine.id)
    assert not inbox.items(OTHER)[0].read
    assert center.my_inbox("../x").items == [] and center.mark_all_read("admin") == 0


def test_only_staff_may_store_an_address_and_only_work_mail():
    center, inbox, _ = make(ready=True)
    view = center.save_prefs(STAFF, ME, email=f"  {ADDRESS.upper()} ", mail_off=False)
    assert view.prefs == NotifyPrefs(email=ADDRESS) and view.can_mail and view.mail_ready
    assert inbox.load_prefs(ME).email == ADDRESS  # 정규화한 값만 저장
    for bad in ("fixture@example.com", "fixture@x.korail.com", f"{ADDRESS}\nBcc: a@b.kr"):
        with pytest.raises(NotWorkMail):
            center.save_prefs(STAFF, ME, email=bad, mail_off=False)
    assert inbox.load_prefs(ME).email == ADDRESS  # 거절된 값은 저장되지 않는다
    for who, key in ((GUEST, "guest-demo"), (ADMIN, "local")):
        with pytest.raises(AddressNotAllowed):
            center.save_prefs(who, key, email=ADDRESS, mail_off=False)
        assert inbox.load_prefs(key) == NotifyPrefs()
    # 받지 않기·주소 지우기
    view = center.save_prefs(STAFF, ME, email="", mail_off=True)
    assert view.prefs == NotifyPrefs(email=None, mail_off=True)
    guest = center.save_prefs(GUEST, "guest-demo", email=None, mail_off=True)
    assert guest.prefs.mail_off and not guest.can_mail


def test_prefs_of_non_staff_never_show_an_address():
    center, inbox, _ = make()
    inbox.save_prefs("guest-demo", NotifyPrefs(email=ADDRESS))  # 파일을 손으로 고친 경우
    view = center.my_prefs(GUEST, "guest-demo")
    assert view.prefs.email is None and not view.can_mail and not view.mail_ready


def test_admin_overview_has_names_and_counts_only():
    center, _, admin = make()
    first = Notification(
        id=new_notification_id(), audience="admin", kind="feedback", title="건의 1", link="/admin"
    )
    second = Notification(
        id=new_notification_id(), audience="admin", kind="system", title="안내", link="/admin"
    )
    admin.add(rules.ADMIN_BOX, first, keep=10)
    admin.add(rules.ADMIN_BOX, second, keep=10)
    admin.record(
        MailFailure(at=AT, audience="user", kind="deadline", error="auth", attempt=2, final=True),
        keep=10,
    )
    view = center.admin_overview()
    assert view.notifications_on and not view.setup.ready
    assert view.missing == list(rules.MAIL_SETTING_NAMES)
    assert [n.title for n in view.inbox.items] == ["안내", "건의 1"] and view.inbox.unread == 2
    assert view.failure_count == 1 and view.failures[0].error == "auth"
    assert center.admin_mark_read(first.id) and not center.admin_mark_read("n-0000000000000000")
    assert center.admin_overview().inbox.unread == 1
    assert center.admin_mark_all_read() == 1


def test_admin_desk_works_without_notifications():
    setup = rules.MailSetup(True, False, missing=("FEEDBACK_EMAIL_TO",))
    desk = AdminDesk(center=None, setup=setup)
    view = desk.overview()
    assert not view.notifications_on and view.missing == ["FEEDBACK_EMAIL_TO"]
    assert view.inbox.items == [] and view.failure_count == 0
    assert not desk.mark_read("n-0000000000000000") and desk.mark_all_read() == 0
    assert desk.job_rows() == []
    center, _, _ = make()
    assert AdminDesk(center=center, setup=center.setup).overview().notifications_on
