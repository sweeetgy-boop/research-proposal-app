"""연구 자료 고르기 (ADR 0150). 자료는 모두 지어낸 것이다."""

from datetime import date

import pytest

from rra.domain.models.periodical import Fit, KeyDevice
from rra.domain.rules import periodical_choosing as choosing
from rra.domain.rules import periodical_period as periods
from rra.domain.rules import periodical_research as research
from tests.domain.test_periodical_research import on, study

MONTH = periods.period_of("monthly", date(2027, 1, 5))
SAME = Fit(same=True, why="같은 장치를 다룬다")


def found(n: int, kind="paper", fit=SAME, org="가상대학교", day=date(2027, 1, 7), **more):
    made = study(n, kind, **more)
    own = made.study.model_copy(update={"fit": fit, "org": org})
    return made.model_copy(update={"study": own, "summary": "지어낸 요약", "published": on(day)})


def ids(rows) -> list[str]:
    return [r.item.id for r in rows]


@pytest.mark.parametrize("fit, told", [
    (None, choosing.NO_WHY),
    (Fit(same=True), choosing.NO_WHY),
    (Fit(same=False, why="낱말만 같다"), "낱말만 같다"),
])  # fmt: skip
def test_another_technology_is_shown_with_its_reason_but_never_chosen(fit, told):
    rows = choosing.offers([found(1, fit=fit), found(2)], MONTH)
    assert ids(rows) == ["n2", "n1"] and told in rows[1].notes[0]
    assert [i.id for i in choosing.automatic(rows, 4)] == ["n2"]


def test_this_month_then_a_clear_result_then_another_institute():
    clear = SAME.model_copy(update={"clear": True})
    old = found(1, fit=clear, day=date(2026, 11, 3))
    plain = found(2)
    known = found(3, fit=clear, org="이미 고른 곳")
    best = found(4, fit=clear, org="다른 곳")
    rows = choosing.offers([old, plain, known, best], MONTH, orgs=["이미 고른 곳"])
    assert ids(rows) == ["n4", "n3", "n2", "n1"]


def test_a_key_device_without_its_evidence_says_so():
    bare = SAME.model_copy(update={"device": KeyDevice(device="가상 장치")})
    whole = KeyDevice(device="가상 장치", title="지어낸 문서", link="https://a.kr", quote="핵심")
    fine = SAME.model_copy(update={"device": whole})
    rows = choosing.offers([found(1, fit=bare), found(2, fit=fine)], MONTH)
    assert [r.notes for r in rows] == [(choosing.NO_BASIS,), ()]
    assert all(r.usable for r in rows)


def test_old_used_and_unread_ones_are_left_to_the_editor():
    old = found(1, day=date(2020, 1, 1))
    used = found(2)
    unread = found(3).model_copy(update={"summary": ""})
    rows = choosing.offers([old, used, unread], MONTH, taken=[research.key(used.study)])
    assert not any(r.usable for r in rows) and choosing.automatic(rows, 4) == []
    assert all(r.notes for r in rows)


def test_two_of_a_kind_or_of_one_institute_come_last():
    rows = choosing.offers(
        [found(1, org="가"), found(2, org="나"), found(3, "patent", org="가"),
         found(4, "patent", org="다")], MONTH,
    )  # fmt: skip
    assert [i.id for i in choosing.automatic(rows, 2)] == ["n1", "n4"]


@pytest.mark.parametrize("text, refused", [
    ("점검 장치를 개발했다.", True),
    ("점검 장치를 개발하는 것이 목표였다.", False),
    ("점검 장치 개발을 목표로 한 과제다.", False),
])  # fmt: skip
def test_a_project_without_results_tells_only_its_aim(text, refused):
    made = study(1, "project").study
    said = lambda s: research.NO_RESULT in set(research.claims(s, text, MONTH.end))  # noqa: E731
    assert said(made) is refused
    assert not said(made.model_copy(update={"results": True}))


def test_results_are_read_from_the_summary():
    assert research.has_results("시험용 장치를 개발하였다")
    assert not research.has_results("시험용 장치를 개발한다. 연구 목표는 정확도 향상이다")
