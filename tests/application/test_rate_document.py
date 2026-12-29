"""한 줄 평가의 작업 순서 (ADR 0131) — 메모리 저장소."""

from __future__ import annotations

import pytest

from rra.adapters.ratings import MemoryRatingKey, MemoryRatingStore
from rra.application.ports.rating_store import RatingStoreUnavailable
from rra.application.usecases.rate_document import RateDocument
from rra.domain.models.rating import RatingsSettings
from rra.domain.rules.ratings import RatingRejected

CFG = RatingsSettings.model_validate(
    {
        "enabled": True,
        "choices": [{"key": "good", "label": "예"}, {"key": "poor", "label": "아니오"}],
        "kinds": ["slides"],
    }
)
DOC = ("doc", "d-aaaaaaaaaaaa", "slides")


class Trial:
    def is_test_owner(self, owner: str) -> bool:
        return owner == "staff-test"


def desk(store=None) -> RateDocument:
    return RateDocument(store or MemoryRatingStore(), CFG, keys=MemoryRatingKey(), trial=Trial())


def answer(d, choice="good", hours=None, *, owner="staff-a", is_admin=False, doc=DOC):
    d.answer(*doc, owner=owner, is_admin=is_admin, choice=choice, hours=hours)


def test_asks_once_and_counts_once():
    d = desk()
    assert d.ask(*DOC, is_admin=False) is True
    assert d.ask(*DOC, is_admin=False) is False
    answer(d, hours=3)
    answer(d, "poor")  # 두 번째 답은 세지 않는다
    tally = d.store.totals()["slides"].waiting
    assert tally.counts == {"good": 1} and tally.hours_sum == 3


def test_answer_without_being_asked_is_dropped():
    d = desk()
    answer(d)
    assert d.store.totals() == {}


def test_skip_closes_without_counting():
    d = desk()
    d.ask(*DOC, is_admin=False)
    answer(d, None)
    answer(d)
    assert d.store.totals() == {} and d.ask(*DOC, is_admin=False) is False


def test_wrong_hours_can_be_corrected():
    d = desk()
    d.ask(*DOC, is_admin=False)
    with pytest.raises(RatingRejected):
        answer(d, hours=0)
    answer(d, hours=2)
    assert d.store.totals()["slides"].waiting.hours_count == 1


def test_test_accounts_are_asked_but_not_counted():
    d = desk()
    assert d.ask(*DOC, is_admin=False)
    answer(d, owner="staff-test")
    assert d.store.totals() == {}


def test_admin_and_other_kinds_are_not_asked():
    d = desk()
    assert d.ask(*DOC, is_admin=True) is False
    assert d.ask("doc", "d-bbbbbbbbbbbb", "report", is_admin=False) is False
    assert d.ask(*DOC, is_admin=False) is True  # 관리자가 먼저 받아도 주인의 물음은 남아 있다
    answer(d, is_admin=True)
    assert d.store.totals() == {}


def test_broken_store_never_blocks_the_document():
    class Broken:
        def _no(self, *a):
            raise RatingStoreUnavailable()

        claim = close = add = totals = _no

    d = desk(Broken())
    assert d.ask(*DOC, is_admin=False) is False
    answer(d)
    with pytest.raises(RatingStoreUnavailable):
        d.summary()


def test_no_secret_means_no_question():
    class NoKey:
        def secret(self):
            raise RatingStoreUnavailable("key")

    d = RateDocument(MemoryRatingStore(), CFG, keys=NoKey())
    assert d.ask(*DOC, is_admin=False) is False
    answer(d)
    assert d.store.totals() == {} and d.summary()[0].counts is None
