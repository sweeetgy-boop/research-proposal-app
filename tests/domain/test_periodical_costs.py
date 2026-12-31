"""한 호의 비용과 이번 달 합계 (ADR 0153). 금액은 지어낸 것."""

from __future__ import annotations

from datetime import date

import pytest

from rra.domain.models.periodical import CoverImage
from rra.domain.models.periodical_records import Payment
from rra.domain.rules import periodical_costs as rules
from tests.periodicals import issue, settings


def pay(at: str, usd: float, which="weekly-20270104", kind="write", unpriced=0) -> Payment:
    return Payment(at=at, issue=which, kind=kind, usd=usd, unpriced=unpriced)


def an_issue(text=0.0, picture=None, lost=0.0):
    i = issue(text_cost_usd=text)
    images = [
        CoverImage(sha="a" * 64, topic="t1", width=1, height=1, cost_usd=picture, created_at="1")
    ]
    cover = i.cover.model_copy(
        update={"images": images if picture is not None else [], "lost_usd": lost}
    )
    return i.model_copy(update={"cover": cover})


def test_everything_counts_text_pictures_and_lost_ones():
    i = an_issue(text=1.0, picture=0.25, lost=0.25)
    assert rules.of_issue(i.id, i, []).usd == 1.5


def test_what_the_record_does_not_know_is_told_apart():
    i = an_issue(text=3.0)
    got = rules.of_issue(i.id, i, [pay("2027-01-05T00:00:00+00:00", 1.0)])
    assert (got.usd, got.before) == (3.0, 2.0)


def test_money_spent_before_a_crash_counts_though_the_issue_never_heard_of_it():
    i = an_issue(text=1.0)
    rows = [pay("2027-01-05T00:00:00+00:00", 1.0), pay("2027-01-05T00:01:00+00:00", 0.5)]
    got = rules.of_issue(i.id, i, rows)
    assert (got.usd, got.before) == (1.5, 0)


def test_the_month_is_the_korean_one_and_an_issue_may_span_two():
    i = an_issue(text=1.75)
    rows = [
        pay("2026-12-31T14:59:59+00:00", 1.0),  # 12월 31일 밤
        pay("2026-12-31T15:00:00+00:00", 0.5),  # 1월 1일 0시
        pay("2027-01-31T14:59:00+00:00", 0.25),
        pay("2027-01-31T15:00:00+00:00", 8.0, which="weekly-20270125"),  # 없앤 호, 2월
    ]
    got = rules.board([(i.id, i)], rows, date(2027, 1, 31))
    assert (got.month, got.month_usd, got.before) == (date(2027, 1, 1), 0.75, 0)
    assert [(r.issue, r.usd) for r in got.rows] == [(i.id, 1.75), ("weekly-20270125", 8.0)]


def test_costs_from_before_the_record_are_never_in_the_month():
    i = an_issue(text=4.0)
    got = rules.board([(i.id, i)], [], date(2027, 1, 5))
    assert (got.month_usd, got.before) == (0, 4.0)


@pytest.mark.parametrize(
    ("usd", "said"),
    [(4.99, ""), (5.0, ""), (5.01, "5달러를 넘었습니다"), (10.0, "상한(10달러)에 닿아")],
)
def test_the_notice_and_the_cap_come_from_the_settings(usd, said):
    cfg, i = settings(), an_issue(text=usd)
    got = rules.of_issue(i.id, i, [])
    told = rules.notice(got, cfg)
    assert (said in told) and bool(told) == bool(said)
    assert rules.left(got, cfg) == pytest.approx(max(0, 10 - usd))


def test_calls_without_a_price_are_said():
    i = an_issue(text=6.0).model_copy(update={"unpriced_calls": 2})
    assert "2건은 이 금액에 들어 있지 않습니다" in rules.notice(
        rules.of_issue(i.id, i, []), settings()
    )


def test_a_time_that_cannot_be_read_belongs_to_no_month():
    assert rules.month_of("어제") is None
