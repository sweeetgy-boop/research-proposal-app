"""오류·건의 접수 창구 (ADR 0098) — 메모리·파일 저장소와 가짜 알림으로. 글은 모두 지어낸 것."""

from __future__ import annotations

import stat
from datetime import UTC, date, datetime, timedelta

import pytest

from rra.adapters import system
from rra.adapters.fake.feedback import MemoryFeedbackStore
from rra.adapters.feedback import FileFeedbackStore
from rra.application.ports.feedback_store import FeedbackStorePort
from rra.application.services.feedback_desk import FeedbackDesk, FeedbackThrottled
from rra.domain.models.feedback import FeedbackReport
from rra.domain.models.notification import Delivery
from rra.domain.rules import feedback as rules
from tests.ids import new_feedback_id

OWNER = "staff-0123456789ab"
T0 = datetime(2026, 12, 20, 0, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self) -> str:
        return self.now.isoformat()

    def tick(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class RecordingNotifier:
    def __init__(self, *, fail: bool = False, deliveries=None):
        self.sent: list = []
        self.fail = fail
        self.deliveries = deliveries

    async def notify(self, note):
        self.sent.append(note)
        if self.fail:
            raise RuntimeError("알림 포트가 고장")
        if self.deliveries is not None:
            return self.deliveries
        return [Delivery(channel="admin", status="sent"), Delivery(channel="mail", status="queued")]


def desk(store=None, notifier=None, **settings) -> tuple[FeedbackDesk, Clock]:
    clock = Clock()
    return (
        FeedbackDesk(
            store if store is not None else MemoryFeedbackStore(),
            notifier,
            rules.FeedbackSettings(**settings),
            version="abc1234",
            clock=clock,
            new_token=system.new_token,
        ),
        clock,
    )


async def send(d: FeedbackDesk, **over):
    base = dict(
        owner=OWNER,
        principal_kind="staff",
        kind="bug",
        text="표가 잘려 보입니다.",
        path="/runs/20261219103000-ab12cd34/draft?tab=2",
        screen="③ 초안 보기",
    )
    return await d.submit(**{**base, **over})


async def test_submit_stores_five_items_and_notifies_admin_without_owner():
    notifier = RecordingNotifier()
    d, _ = desk(notifier=notifier)
    accepted = await send(d)
    [saved] = d.store.items()
    assert saved.owner == OWNER  # 저장소 안에만 있다
    assert (saved.text, saved.screen, saved.path, saved.account_kind, saved.app_version) == (
        "표가 잘려 보입니다.",
        "③ 초안 보기",
        "/runs/:id/draft",
        "staff",
        "abc1234",
    )
    assert saved.created_at == T0.isoformat() and saved.status == "new"
    assert accepted.notified and not hasattr(accepted.report, "owner")
    [note] = notifier.sent
    assert (note.audience, note.kind, note.link, note.actor) == (
        "admin",
        "feedback",
        "/admin?tab=feedback",
        OWNER,
    )
    assert note.mail.subject == "[Research Studio] 오류 또는 건의 — ③ 초안 보기"
    mail_text = note.mail.subject + "\n".join(note.mail.lines)
    assert OWNER not in mail_text and "20261219103000" not in mail_text
    assert "계정: 직원" in note.mail.lines


async def test_notifier_failure_or_absence_never_fails_the_intake():
    d, clock = desk(notifier=RecordingNotifier(fail=True))
    assert (await send(d)).notified is False
    d2, _ = desk(notifier=None)
    assert (await send(d2)).notified is False
    d3, _ = desk(notifier=RecordingNotifier(deliveries=[]))  # 알림이 꺼진 자리 표시
    assert (await send(d3)).notified is False
    assert len(d.store.items()) == len(d2.store.items()) == len(d3.store.items()) == 1


async def test_rejects_bad_input_before_storing():
    d, _ = desk(notifier=RecordingNotifier())
    for over, reason in (
        ({"text": "  \n"}, "empty"),
        ({"kind": "x"}, "kind"),
        ({"text": "가" * 2001}, "too_long"),
    ):
        with pytest.raises(rules.FeedbackRejected) as caught:
            await send(d, **over)
        assert caught.value.reason == reason
    assert d.store.items() == [] and d.notifier.sent == []


async def test_intake_spacing_and_daily_cap_per_person():
    d, clock = desk(notifier=RecordingNotifier(), min_interval_seconds=10, per_day=2)
    await send(d)
    with pytest.raises(FeedbackThrottled) as caught:
        await send(d)
    assert caught.value.reason == "too_soon" and caught.value.retry_after == 10
    await send(d, owner="guest-e2e", principal_kind="guest")  # 다른 사람은 따로 센다
    clock.tick(10)
    await send(d)
    clock.tick(10)
    with pytest.raises(FeedbackThrottled) as caught:
        await send(d)
    assert caught.value.reason == "daily_cap" and "한 시간쯤" in caught.value.message
    clock.tick(24 * 3600)
    await send(d)
    assert len(d.store.items()) == 4


async def test_list_status_and_count():
    d, clock = desk(notifier=None, min_interval_seconds=0)
    first = (await send(d, kind="bug")).report
    clock.tick(60)
    second = (await send(d, kind="idea", principal_kind="guest")).report
    assert [r.id for r in await d.reports()] == [second.id, first.id]
    assert (await d.set_status(first.id, "done")).status == "done"
    assert await d.set_status("f-0000000000000000", "seen") is None
    assert await d.set_status("../x", "seen") is None
    assert [r.id for r in await d.reports(status="done")] == [first.id]
    assert await d.totals() == {"new": 1, "seen": 0, "done": 1, "total": 2}
    assert await d.count(date(2026, 12, 20), date(2026, 12, 20)) == {"bug": 1, "idea": 1}
    assert await d.count(date(2026, 12, 21)) == {"bug": 0, "idea": 0}
    assert len(await d.reports(limit=1)) == 1


async def test_guest_sessions_are_counted_apart_but_share_an_account_cap():
    """여럿이 쓰는 공용 계정 — 보낸 적 없는 사람이 "방금 보낸 것이 접수됐습니다" 를 받지 않는다."""
    notifier = RecordingNotifier()
    d, clock = desk(notifier=notifier, min_interval_seconds=10, per_day=5, guest_per_day=3)
    guest = dict(owner="guest-e2e", principal_kind="guest")
    await send(d, **guest, session="cookie-a")
    await send(d, **guest, session="cookie-b")  # 다른 세션 — 10초 안이어도 받는다
    with pytest.raises(FeedbackThrottled) as caught:
        await send(d, **guest, session="cookie-a")
    assert caught.value.reason == "too_soon"
    await send(d, **guest, session="cookie-c")
    with pytest.raises(FeedbackThrottled) as caught:  # 공용 계정 전체 상한(3)
        await send(d, **guest, session="cookie-d")
    assert caught.value.reason == "guest_cap" and caught.value.retry_after == 3600
    await send(d, session="cookie-d")  # 사번 계정은 공용 계정 상한과 무관
    rows = d.store.items()
    assert all("cookie" not in r.model_dump_json() for r in rows)  # 세션 원문은 저장하지 않는다
    assert {r.intake for r in rows if r.account_kind == "guest"} == {
        rules.intake_key("guest-e2e", "guest", c) for c in ("cookie-a", "cookie-b", "cookie-c")
    }
    assert [r.intake for r in rows if r.account_kind == "staff"] == [""]
    assert {n.actor for n in notifier.sent} == {"guest-e2e", OWNER}  # 메일 묶음은 계정 기준
    assert all("intake" not in v.model_dump() for v in await d.reports())


@pytest.fixture(params=["memory", "file"])
def store(request, tmp_path):
    return (
        MemoryFeedbackStore()
        if request.param == "memory"
        else FileFeedbackStore(tmp_path / "reports")
    )


def make(i: int, owner: str = OWNER) -> FeedbackReport:
    return FeedbackReport(
        id=new_feedback_id(),
        kind="bug",
        text=f"지어낸 내용 {i}",
        screen="홈",
        path="/",
        account_kind="staff",
        created_at=(T0 + timedelta(minutes=i)).isoformat(),
        owner=owner,
    )


def test_store_port_conformance(store):
    assert isinstance(store, FeedbackStorePort)
    rows = [make(i) for i in range(5)]
    for row in rows:
        store.add(row, keep=3)
    assert [r.id for r in store.items()] == [r.id for r in rows[2:]]
    assert store.times_of(OWNER) == [r.created_at for r in rows[2:]]
    assert store.times_of("guest-other") == []
    assert store.guest_times() == []
    guest_row = make(9, owner="guest-e2e").model_copy(
        update={"account_kind": "guest", "intake": "guest-e2e#abc"}
    )
    store.add(guest_row, keep=10)
    assert store.times_of("guest-e2e#abc") == [guest_row.created_at]
    assert store.times_of("guest-e2e") == []  # 공용 계정은 세션 키로만 센다
    assert store.guest_times() == [guest_row.created_at]
    changed = store.set_status(rows[4].id, "seen")
    assert changed is not None and changed.status == "seen"
    assert next(r for r in store.items() if r.id == rows[4].id).status == "seen"
    assert store.set_status(rows[0].id, "done") is None  # 이미 밀려난 것


def test_file_store_permissions_and_unknown_rows(tmp_path):
    root = tmp_path / "feedback" / "reports"
    other = tmp_path / "feedback" / "similar_choices.jsonl"  # 같은 폴더의 다른 기록
    other.parent.mkdir(parents=True)
    other.write_text('{"keep": "me"}\n', "utf-8")
    store = FileFeedbackStore(root)
    store.add(make(1), keep=10)
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600
    with store.path.open("a", encoding="utf-8") as handle:
        handle.write('{"id": "f-1111111111111111", "kind": "later"}\nnot json\n')
    assert len(store.items()) == 1  # 모르는 줄은 목록에서만 빠진다
    store.add(make(2), keep=10)
    assert '"later"' in store.path.read_text("utf-8")  # 다시 써도 남아 있다
    assert other.read_text("utf-8") == '{"keep": "me"}\n'  # 다른 기록은 건드리지 않는다
    assert sorted(p.name for p in root.iterdir() if not p.name.startswith(".")) == ["reports.jsonl"]
