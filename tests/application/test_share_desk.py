"""공유와 의견 창구 (ADR 0103) — 파일 저장소 + 가짜 로그인 저장소·문서·알림으로. 사번 원문이 저장
파일에 남지 않는다, 알림이 깨져도 공유·의견은 된다, 받는 사람의 순번. 자료는 지어낸 것."""

from __future__ import annotations

import pytest

from rra.adapters import system
from rra.adapters.fake.auth import FAKE_STAFF, ScriptedAuthStore
from rra.adapters.shares import FileShareStore
from rra.application.ports import DocNotFound
from rra.application.services.share_desk import ShareDesk, ShareForbidden
from rra.domain.models import Principal
from rra.domain.models.project import WorkDoc
from rra.domain.models.shares import SharesSettings
from rra.domain.rules import auth_policy
from rra.domain.rules.shares import ShareRejected
from tests.ids import new_comment_id, new_share_id

OWNER_NO, OTHER_NO = FAKE_STAFF
AUTH = ScriptedAuthStore()


def who(number: str) -> Principal:
    return auth_policy.staff_principal(AUTH.verify_staff(number))


OWNER, OTHER = who(OWNER_NO), who(OTHER_NO)
DOC = WorkDoc(
    id="d-aaaaaaaaaaaa",
    user=auth_policy.run_user(OWNER),
    kind="report",
    title="지어낸 보고서",
    content={"values": {}},
)


class Docs:
    def __init__(self, *docs: WorkDoc) -> None:
        self.docs = {d.id: d for d in docs}

    def get_doc(self, user: str, doc_id: str, version=None) -> WorkDoc:
        doc = self.docs.get(doc_id)
        if doc is None or doc.user != user:
            raise DocNotFound(doc_id)
        return doc


class Notifier:
    def __init__(self, broken: bool = False) -> None:
        self.sent: list = []
        self.broken = broken

    async def notify(self, n):
        if self.broken:
            raise RuntimeError("알림 고장")
        self.sent.append(n)
        return []


def desk(tmp_path, notifier=None, docs=None) -> ShareDesk:
    return ShareDesk(
        FileShareStore(tmp_path / "shares"),
        docs or Docs(DOC),
        AUTH,
        notifier,
        SharesSettings(),
        clock=lambda: "2026-12-21T00:00:00+00:00",
        new_token=system.new_token,
    )


async def test_staff_numbers_never_reach_the_files(tmp_path):
    notifier = Notifier()
    d = desk(tmp_path, notifier)
    owner = d.role(DOC, OWNER)
    share, created = await d.share(owner, staff_no=OTHER_NO, level="comment", memo="검토")
    assert created and share.recipient == auth_policy.run_user(OTHER) and share.seq == 1
    r = d.role(DOC, OTHER)
    assert r.role == "commenter" and d.readable(DOC, OTHER) and not d.readable(DOC, OWNER)
    await d.add_comment(r, item_key="whole", body="좋습니다")
    await d.resolve(owner, d.store.comments(DOC.id)[0].id, resolved=True)
    assert [n.user for n in notifier.sent] == [share.recipient, DOC.user, share.recipient]
    assert {n.kind for n in notifier.sent} == {"share"} and {n.actor for n in notifier.sent} == {
        DOC.user,
        share.recipient,
    }
    dump = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.json"))
    assert dump and OTHER_NO not in dump and OTHER_NO.replace("-", "") not in dump
    assert OWNER_NO not in dump


async def test_a_broken_notifier_does_not_fail_the_share(tmp_path):
    d = desk(tmp_path, Notifier(broken=True))
    share, created = await d.share(d.role(DOC, OWNER), staff_no=OTHER_NO, level="view")
    assert created and d.store.shares() == [share]


async def test_only_the_owner_manages_and_resolves(tmp_path):
    d = desk(tmp_path)
    owner = d.role(DOC, OWNER)
    share, _ = await d.share(owner, staff_no=OTHER_NO, level="comment")
    other = d.role(DOC, OTHER)
    with pytest.raises(ShareForbidden):
        await d.share(other, staff_no=OWNER_NO, level="view")
    with pytest.raises(ShareForbidden):
        d.update_share(other, share.id, level="view")
    with pytest.raises(ShareForbidden):
        d.revoke(other, share.id)
    c = await d.add_comment(other, item_key="whole", body="의견")
    with pytest.raises(ShareForbidden):
        await d.resolve(other, c.id, resolved=True)
    admin = d.role(DOC, auth_policy.admin_principal())
    assert admin.role == "admin" and admin.can("read") and not admin.can("comment")
    with pytest.raises(ShareForbidden):
        await d.share(admin, staff_no=OTHER_NO, level="view")
    guest = d.role(DOC, auth_policy.guest_principal("e2e"))
    assert guest.role == "none" and not d.readable(DOC, auth_policy.guest_principal("e2e"))


async def test_limits_and_returning_recipients(tmp_path):
    d = desk(tmp_path)
    d.settings = SharesSettings(max_shares_per_doc=1, max_comments_per_doc=10)
    owner = d.role(DOC, OWNER)
    first, _ = await d.share(owner, staff_no=OTHER_NO, level="comment")
    d.auth = type("Auth", (), {"verify_staff": staticmethod(lambda n: "c" * 64)})()
    with pytest.raises(ShareRejected, match="1명까지"):
        await d.share(owner, staff_no="X-1", level="view")
    d.auth = AUTH
    await d.add_comment(d.role(DOC, OTHER), item_key="whole", body="남긴 의견")
    d.revoke(owner, first.id)
    again, created = await d.share(owner, staff_no=OTHER_NO, level="view")
    assert created and again.seq == first.seq  # 전에 의견을 남긴 사람은 같은 "직원 n"
    for i in range(9):
        await d.add_comment(owner, item_key="whole", body=f"의견 {i}")
    with pytest.raises(ShareRejected, match="10건까지"):
        await d.add_comment(owner, item_key="whole", body="하나 더")


async def test_received_skips_and_drops_missing_docs(tmp_path):
    docs = Docs(DOC)
    d = desk(tmp_path, docs=docs)
    await d.share(d.role(DOC, OWNER), staff_no=OTHER_NO, level="view")
    assert [x.doc.id for x in d.received(OTHER)] == [DOC.id]
    assert d.received(OWNER) == [] and d.received(auth_policy.admin_principal()) == []
    docs.docs.clear()
    assert d.received(OTHER) == [] and d.store.shares() == []


def _doc(i: int, user: str) -> WorkDoc:
    return WorkDoc(id=f"d-{i:012x}", user=user, kind="report", title=f"지어낸 문서 {i}")


async def test_sweep_is_cheap_at_six_hundred_docs(tmp_path):
    """과제 600개 규모 — 의견 파일 600개(공유 300건)를 한 번 훑는 데 1초 안.
    지워진 문서만 정리한다."""
    import time as clock

    from rra.domain.models.shares import Share, ShareComment

    owner = DOC.user
    docs = [_doc(i, owner) for i in range(600)]
    store = FileShareStore(tmp_path / "shares")
    for i, d in enumerate(docs):
        store.save_comment(
            ShareComment(
                id=new_comment_id(),
                doc_id=d.id,
                item_key="whole",
                author=owner,
                body="메모",
                doc_owner=owner,
            )
        )
        if i % 2 == 0:
            store.save_share(
                Share(
                    id=new_share_id(),
                    doc_id=d.id,
                    owner=owner,
                    recipient="staff-bbbbbbbbbbbb",
                    seq=1,
                )
            )
    alive = Docs(*docs[:550])  # 50개는 지워졌다
    d = ShareDesk(
        store, alive, AUTH, None, SharesSettings(), clock=lambda: "", new_token=system.new_token
    )
    started = clock.perf_counter()
    assert d.sweep(force=True) == 50
    took = clock.perf_counter() - started
    assert took < 1.0
    assert len(store.comment_doc_ids()) == 550
    assert {s.doc_id for s in store.shares()} <= {x.id for x in docs[:550]}


async def test_project_field_sweeps_only_once_per_interval(tmp_path):
    from rra.domain.models.project import DocLink, Project

    now = [0.0]
    docs = Docs(DOC)
    d = ShareDesk(
        FileShareStore(tmp_path / "shares"),
        docs,
        AUTH,
        None,
        SharesSettings(sweep_interval_seconds=60),
        clock=lambda: "",
        monotonic=lambda: now[0],
        new_token=system.new_token,
    )
    owner = d.role(DOC, OWNER)
    await d.add_comment(owner, item_key="whole", body="메모")
    project = Project(
        id="p-aaaaaaaaaaaa",
        user=DOC.user,
        documents=[DocLink(doc_id=DOC.id, kind="report", source="doc")],
    )
    assert d.project_summary(project, OWNER) == {DOC.id: {"shares": 0, "open_comments": 1}}
    docs.docs.clear()  # 문서가 지워졌다
    now[0] = 30
    d.project_summary(project, OWNER)
    assert d.store.comment_doc_ids() == [DOC.id]  # 간격 안 — 아직 훑지 않는다
    now[0] = 61
    d.project_summary(project, OWNER)
    assert d.store.comment_doc_ids() == []


async def test_comments_carry_the_doc_owner_for_cheap_sweeps(tmp_path):
    d = desk(tmp_path)
    await d.share(d.role(DOC, OWNER), staff_no=OTHER_NO, level="comment")
    c = await d.add_comment(d.role(DOC, OTHER), item_key="whole", body="의견")
    assert c.doc_owner == DOC.user


async def test_revoking_the_last_share_of_a_doc_already_gone_drops_its_comments(tmp_path):
    """마지막 공유를 거둘 때 문서가 이미 없으면(지우기와 겹친 경우) 그 자리에서 의견도 지운다."""
    docs = Docs(DOC)
    d = desk(tmp_path, docs=docs)
    owner = d.role(DOC, OWNER)
    first, _ = await d.share(owner, staff_no=OTHER_NO, level="comment")
    await d.add_comment(d.role(DOC, OTHER), item_key="whole", body="의견")
    docs.docs.clear()
    d.revoke(owner, first.id)
    assert d.store.comment_doc_ids() == [] and d.store.shares() == []


# ── 지금 상태로 정하는 머리 안내 (ADR 0127) ─────────────────────
class _Notice:
    """가짜 `ShareNoticePort` — 받은 서비스 표를 그대로 돌려준다."""

    def lines(self, doc, services):
        if services.get("broken"):
            raise RuntimeError("비밀 글")
        return [f"안내 {services.get('state', '없음')}"]


def test_live_notices_come_after_the_stored_ones_and_failures_close_the_body():
    from rra.application.ports.share_notices import ShareNoticePort
    from rra.application.services.share_desk import ShareDesk
    from rra.application.usecases.promo_notice import PromoShareNotice
    from rra.domain.models.project import WorkDoc
    from rra.domain.models.shares import SharesSettings

    assert isinstance(_Notice(), ShareNoticePort) and isinstance(
        PromoShareNotice(), ShareNoticePort
    )
    news = {"title": "지어낸 소식", "body": ["가."]}
    doc = WorkDoc(
        id="d-0123456789ab",
        user="staff-aaaaaaaaaaaa",
        project_id="p-0123456789ab",
        kind="promo",
        title="t",
        content={"stage": "final", "kinds": ["news"], "news": news},
    )

    class Projects:
        def get_doc(self, user, doc_id):
            assert (user, doc_id) == (doc.user, doc.id)
            return doc

    desk = ShareDesk(
        None,
        Projects(),
        None,
        None,
        SharesSettings(enabled=True),
        clock=lambda: "",
        notices={"promo": _Notice()},
        new_token=system.new_token,
    )
    body = desk.body(doc, {"state": "주의"})
    assert body.notices[0] == "홍보 단계: 종료" and body.notices[-1] == "안내 주의"
    assert desk.body(doc).notices[-1] == "안내 없음"
    closed = desk.body(doc, {"broken": True})
    assert closed.notices == ("본문을 읽지 못했습니다",) and [i.key for i in closed.items] == [
        "whole"
    ]
