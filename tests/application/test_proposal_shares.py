"""제안서 공유 창구 (ADR 0128) — 가짜 어댑터로. 정리가 없어진 것만 지우는지, 볼 수 없는 제안서에
의견·공유가 막히는지."""

from __future__ import annotations

import pytest

from rra.adapters.fake.shared_proposals import MemoryProposals
from rra.adapters.fake.shares import MemoryShareStore
from rra.application.ports import DocNotFound, DocUnreadable
from rra.application.services.proposal_shares import ProposalDesk, ProposalDocs
from rra.domain.models.run import is_valid_run_id
from rra.domain.models.shares import Share, SharesSettings
from rra.domain.rules import shared_proposal as rules
from tests.domain.test_shared_proposal import CURRENT, FORM, RUN, stored

OWNER = "staff-aaaaaaaaaaaa"


@pytest.fixture
def port():
    port = MemoryProposals()
    port.owners[OWNER] = {RUN: stored()}
    return port


def desk(port, current=lambda: CURRENT) -> ProposalDesk:
    store = MemoryShareStore(is_id=is_valid_run_id)
    store.save_share(Share(doc_id=RUN, owner=OWNER, recipient="staff-bbbbbbbbbbbb", seq=1))
    docs = ProposalDocs(port, FORM, current)
    return ProposalDesk(store, docs, None, None, SharesSettings(), clock=lambda: "")


def test_sweep_removes_only_what_is_gone(port):
    d = desk(port)
    assert d.sweep(force=True) == 0
    port.owners[OWNER][RUN] = None  # 깨짐
    assert d.sweep(force=True) == 0
    kept = port.owners.pop(OWNER)  # 소유자 자리째 안 보임
    assert d.sweep(force=True) == 0 and len(d.store.shares()) == 1
    port.owners[OWNER] = {k: v for k, v in kept.items() if k != RUN}
    assert d.sweep(force=True) == 1 and d.store.shares() == []


def test_reading_closes_on_any_error(port):
    docs = desk(port).projects
    assert docs.get_doc(OWNER, RUN).blocked == ""
    port.owners[OWNER][RUN] = None
    assert docs.get_doc(OWNER, RUN).blocked == rules.UNREADABLE
    with pytest.raises(DocNotFound):
        docs.get_doc(OWNER, RUN[:-1] + "9")
    with pytest.raises(DocUnreadable):
        docs.get_doc("staff-cccccccccccc", RUN)

    def broken():
        raise KeyError("설정")

    port.owners[OWNER][RUN] = stored()
    assert desk(port, broken).projects.get_doc(OWNER, RUN).blocked == rules.UNREADABLE


def test_only_pictures_in_the_body_are_asked_for(port):
    docs = desk(port).projects
    doc = docs.get_doc(OWNER, RUN)
    for key, image in doc.images.items():
        port.pictures[(OWNER, RUN, image.ref)] = (b"x", "image/png")
        assert docs.image(doc, key) == (b"x", "image/png")
        assert docs.image(doc, image.ref) is None
