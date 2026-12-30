"""막 쓴 월간호의 글을 홀로 서게 — 글은 모두 지어낸 것이다."""

from datetime import date

import pytest

from rra.domain.models.periodical_content import NoteBlock, Sentence
from rra.domain.rules import periodical_month as month
from rra.domain.rules import periodical_month_parts as parts
from rra.domain.rules import periodical_plans as plans
from rra.domain.rules import periodical_polish as polish
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_values import tight_units
from tests import periodical_full_month as full
from tests.periodical_ai import CFG


def said(*rows, by="ai"):
    return [Sentence(text=t, sources=["n1"], by=by) for t in rows]


@pytest.mark.parametrize("rows, left", [
    (["또한 가상 역을 고쳤다."], ["가상 역을 고쳤다."]),
    (["이에 가상 역을 고쳤다.", "한편, 가상 문을 달았다."], ["가상 문을 달았다."]),
    (["이는 처음이다."], []),
    (["가상 역을 고쳤다.", "또한 문을 달았다."], ["가상 역을 고쳤다.", "또한 문을 달았다."]),
    (["이로운 가상 역이다."], ["이로운 가상 역이다."]),
    (["특히한 가상 역이다."], ["특히한 가상 역이다."]),
])  # fmt: skip
def test_the_first_sentence_stands_alone(rows, left):
    assert [s.text for s in polish.opened(said(*rows))] == left


def test_a_person_may_start_as_they_like():
    mine = said("또한 가상 역을 고쳤다.", by="person")
    assert polish.opened(mine) == mine


def test_an_emptied_box_is_filled_from_the_summary_or_left_out():
    whole = full.content()
    whole.news[0].body = []
    whole.news[1].body = said("이에 문을 달았다.")
    whole.news[1].title.sources = ["없는 소식"]
    whole.highlights[4].body = []
    whole.deep.notes[0].body = []
    whole.deep.dark.body = []
    base = texts.ground(full.items(18), CFG, None)
    kept = polish.stored(full.items(18), base, CFG.text.sentence_chars)
    done, gone = polish.standing(whole, kept)
    assert done.news[0].body[0].text == "가상 기관이 지어낸 설비를 고쳤다." and len(done.news) == 9
    assert all(h.body for h in done.highlights) and len(done.highlights) == 5
    assert [n.id for n in done.deep.notes] == ["b2"] and gone == 2
    assert done.deep.dark.title.text  # 견준 두 값이 있으면 제목이 도해의 이름이다
    whole.deep.diagrams = whole.deep.diagrams[:1]
    done, gone = polish.standing(whole, kept)
    assert done.deep.dark == NoteBlock(id="dark") and gone == 3


@pytest.mark.parametrize("text, made", [
    ("3.7 %와 20 km, 5 kg", "3.7%와 20km, 5kg"),
    ("300 km/h 로", "300km/h 로"),
    ("3 members, 5 kinds", "3 members, 5 kinds"),
    ("10 개 역, 2 만 명", "10 개 역, 2 만 명"),
])  # fmt: skip
def test_symbols_are_written_against_the_number(text, made):
    assert tight_units(text) == made


@pytest.mark.parametrize("text, there", [
    ("1월 14일에 열었다", True), ("2031. 1. 14. 고시", True), ("on 14 January 2031", True),
    ("Jan. 14, 2031", True), ("11월 14일에", False), ("1월 140일", False),
    ("2030년 1월 14일", False),
    ("1월 14일간", False), ("January 1", False), ("", False),
])  # fmt: skip
def test_a_day_is_known_only_when_the_source_writes_it(text, there):
    assert month.names_day(text, date(2031, 1, 14)) is there


def test_the_day_it_happened_is_kept_only_when_it_was_checked():
    whole, issue = full.content(), full.issue()
    line = whole.flow.weeks[1].lines[0]
    line.day, line.happened = whole.flow.weeks[1].start, True
    items = {i.id: i for i in issue.items}
    known = month.event_days(whole)
    kept = month.with_weeks(whole, issue, items, known).flow.weeks[1].lines
    assert any(x.happened and x.day == line.day for x in kept)
    unknown = month.with_weeks(whole, issue, items).flow.weeks[1].lines
    assert not any(x.happened for x in unknown)


def test_a_plan_written_as_done_elsewhere_is_told():
    whole = full.content()
    line = whole.flow.weeks[0].lines[0]
    line.text = Sentence(text="가상 노선 고시 예정 발표", sources=["n1"])
    whole.flow.lead = said("가상 노선이 고시되었고 새 역이 열렸다.")
    assert plans.uneven(whole) == [("한 달의 흐름의 첫 글", whole.flow.lead[0].text)]
    whole.flow.lead = said("가상 노선이 고시될 예정이고 새 역이 열렸다.")
    assert plans.uneven(whole) == []
    assert plans.noun_hides_plan("가상 역 개통", "가상 역을 내년에 개통할 계획이다.")
    assert not plans.noun_hides_plan("가상 역 개통 계획 발표", "가상 역을 내년에 개통할 계획이다.")
    assert not plans.noun_hides_plan("가상 역 개통", "가상 역을 개통했다.")


def test_the_sources_stay_under_the_limit_with_every_week_and_field():
    rows = full.items(40)
    kept = parts.within_sources(rows, full.PERIOD, ["n1", "n2"], ["n3"], 2, 20)
    assert len(kept) == 20 and {"n1", "n2", "n3"} <= {i.id for i in kept}
    assert {i.field for i in kept} == set(full.FIELDS)
    assert parts.within_sources(rows[:20], full.PERIOD, [], [], 2, 20) == rows[:20]


def test_a_summary_pasted_as_it_is_is_told():
    whole = full.content()
    items = full.items(18)
    text = "가상 기관이 지어낸 설비 여덟 대를 새로 달고 석 달 동안 살펴보았다."
    items[0].summary = f"{text} 짧은 글이다."
    row = whole.highlights[0]

    def where(body):
        row.body = [Sentence(text=body, sources=[items[0].id])]
        return polish.copied(whole, items, 0.9)

    assert where(text) == [f"highlights.{row.id}"]
    assert where(text.replace("새로 달고", "새로달고").replace("살펴보았다", "살펴봤다"))
    assert not where("가상 기관은 새 설비가 석 달 동안 잘 도는지 보았다고 밝혔다.")
    assert not where("짧은 글이다.")  # 짧은 말은 우연히 같을 수 있다
