"""수와 조건 (ADR 0147) — 자료의 조건이 글에서 빠지면 짚고, 있으면 조용하다. 글은 지어낸 것이다."""

from __future__ import annotations

import pytest

from rra.domain.rules.periodical_colors import contrast, palette_of, weak_pairs
from rra.domain.rules.periodical_numbers import facts_in, lost_conditions, unknown_numbers
from tests.periodicals import settings

CFG = settings()


def lost(text: str, source: str, near: str = "") -> list[str]:
    facts = facts_in(source, conditions=CFG.conditions)
    assert unknown_numbers(text, [f.text for f in facts]) == []
    return [label for _, label in lost_conditions(text, facts, CFG.conditions, near)]


@pytest.mark.parametrize(
    ("source", "bad", "good", "label"),
    [
        ("최대 600km까지 달린다.", "600km를 달린다.", "최고 600km를 달린다.", "최대"),
        ("비용이 약 30억 원 든다.", "30억 원이 든다.", "약 30억 원이 든다.", "약"),
        ("사고를 20% 줄이는 것이 목표다.", "사고를 20% 줄였다.", "20% 감축이 목표다.", "목표"),
        ("3시간 이상 걸린다.", "3시간 걸린다.", "3시간 넘게 걸린다.", "이상"),
        ("오차는 5mm 이내다.", "오차는 5mm다.", "오차는 5mm 이하다.", "이하"),
        ("2030년 개통할 예정이다.", "2030년에 개통했다.", "2030년 개통 예정이다.", "예정"),
        ("시연에서 120km로 달렸다.", "120km로 달렸다.", "시연에서 120km로 달렸다.", "시험"),
        ("It ran at up to 600 km/h.", "시속 600km로 달렸다.", "최대 시속 600km로 달렸다.", "최대"),
        ("The target is $300 million.", "3억 달러를 쓴다.", "3억 달러가 목표다.", "목표"),
    ],
)
def test_a_dropped_condition_is_told(source, bad, good, label):
    assert lost(bad, source) == [label]
    assert lost(good, source) == []


def test_conditions_stay_with_their_own_number():
    source = "최대 600km로 달렸고, 비용은 30억 원이다. 계약 3건을 맺었다."
    assert lost("비용은 30억 원이고 계약은 3건이다.", source) == []
    assert lost("99%에서 83%로 떨어졌다.", "약 99%에서 83%로 떨어졌다.") == ["약"]


def test_the_same_number_with_two_conditions_needs_only_one():
    source = "10% 이상인 곳과 10% 이하인 곳이 있다."
    assert lost("10% 이상인 곳을 봤다.", source) == []
    assert lost("10%인 곳을 봤다.", source) != []


def test_a_big_figure_takes_the_condition_from_the_words_beside_it():
    assert lost("600km", "최대 600km", near="최대 속도를 낸 시험 차량") == []
    assert lost("600km", "최대 600km", near="시험 차량") == ["최대"]


@pytest.mark.parametrize(
    ("text", "found"),
    [("601km를 달렸다.", ["601km"]), ("600kg이다.", ["600kg"]), ("수백 명이 왔다.", ["수백 명"])],
)
def test_numbers_that_are_not_in_the_source(text, found):
    assert unknown_numbers(text, [f.text for f in facts_in("600km를 달렸다.")]) == found


def test_a_heap_of_digits_does_not_break_the_reading():
    assert facts_in("번호 " + "1" * 20_000) and facts_in("1," * 10_000)


def test_facts_hold_only_the_number_not_the_words_around_it():
    facts = facts_in("가상 노선은 90분에서 30분으로 줄고 절반이 바뀐다.")
    assert [f.text for f in facts] == ["90분", "30분", "절반"]
    assert facts[0].measure.model_dump() == {"value": "90", "unit": "분"}


# ── 색 ───────────────────────────────────────────────────
@pytest.mark.parametrize("palette", CFG.palettes, ids=lambda p: p.id)
def test_every_palette_is_readable(palette):
    assert weak_pairs(palette) == []


def test_contrast_is_the_wcag_ratio():
    assert round(contrast("#000000", "#FFFFFF"), 1) == 21.0
    assert contrast("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)
    pale = CFG.palettes[0].model_copy(update={"muted": "#BBBBBB"})
    assert {x[0] for x in weak_pairs(pale)} == {"muted"}


def test_palette_falls_back_to_a_known_one():
    assert palette_of(CFG.palettes, "", "gone", "teal").id == "teal"
    assert palette_of(CFG.palettes, "gone").id == CFG.palettes[0].id
