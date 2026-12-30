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


@pytest.mark.parametrize(
    ("said", "unit"),
    [
        ("받침 6본이지만", "본"), ("받침 6본뿐이다", "본"), ("받침 6본까지", "본"),
        ("4차원 모형", "차원"), ("2차 시험", "차"), ("1호기이며", "호기"), ("5단계로", "단계"),
        ("5량이다", "량"), ("3종류였다", "종류"), ("4인치이다", "인치"), ("7마리였다", "마리"),
        ("가상 시설을 쓰는 3 장애인", "장애인"),
    ],
)  # fmt: skip
def test_the_unit_is_the_word_without_its_ending(said, unit):
    assert [f.measure.unit for f in facts_in(f"가상 역은 {said} 새로 바꿨다.")] == [unit]


def test_an_ending_does_not_make_a_new_number():
    assert unknown_numbers("받침은 모두 6본이지만 튼튼하다.", ["6본"]) == []
    assert unknown_numbers("받침은 모두 9본이지만 튼튼하다.", ["6본"])
    assert unknown_numbers("4차 모형을 만들었다.", ["4차원"])


@pytest.mark.parametrize(
    ("source", "label"),
    [
        ("Noise fell by 23% in laboratory tests.", "시험"),
        ("Noise fell by 23% in field trials.", "시험"),
        ("Noise fell by 23% during early track tests.", "시험"),
        ("In laboratory tests, cost fell by 41%, and noise fell by 23%.", "시험"),
        ("In field trials, noise fell by 23%.", "시험"),
        ("현장 시험에서는, 소음이 23% 줄었다.", "시험"),
        ("Experiments showed that noise fell by 23%.", "시험"),
        ("Noise fell by 23% during the pilot.", "시험"),
        ("During the pilot, cost fell by 41%, and noise fell by 23%.", "시험"),
        ("In simulations, noise fell by 23%.", "모의 계산"),
    ],
)
def test_where_a_result_was_seen_binds_the_whole_sentence(source, label):
    assert lost("소음이 23% 줄었다.", source) == [label]
    where = "시험에서는" if label == "시험" else "모의 계산에서는"
    assert lost(f"{where} 소음이 23% 줄었다.", source) == []


def test_after_a_test_a_result_is_the_result_of_the_test():
    for source in ("After laboratory tests, noise fell by 23%.",
                   "After field trials, engineers found noise 23% lower."):  # fmt: skip
        assert lost("소음이 23% 줄었다.", source) == ["시험"]


def test_an_opening_about_something_else_binds_nothing():
    for source in (
        "In the city, noise fell by 23%.",
        "The laboratory, opened in 2026, is large. Noise fell by 23%.",
        "In 2026 tests ended. In service, noise fell by 23%.",
        "After laboratory tests, the operator ordered pads worth 23%.",
        "After field trials, the improved pads cover 23%.",
        "In light of field trials, noise fell by 23%.",
        "In line with laboratory tests, noise fell by 23%.",
        "In parallel with field trials, noise fell by 23%.",
        "On completion of field trials, noise fell by 23%.",
        "In addition to field trials, noise fell by 23%.",
        "In contrast to laboratory tests, noise fell by 23%.",
    ):
        assert lost("소음이 23% 줄었다.", source) == []
