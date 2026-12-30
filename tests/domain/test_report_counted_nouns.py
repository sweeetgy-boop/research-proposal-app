"""세는 단위 없이 이름씨에 붙은 수, 대상이 다른 셈, 최고·최대, 까닭의 차례 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.domain.models.final_report_settings import WritingSettings
from rra.domain.rules import counted_nouns, number_words, report_checks, report_compare
from rra.domain.rules import report_writing as rw
from rra.domain.rules.report_checks import DOUBTS, LOOK, UNSURE, Doubt

CFG = WritingSettings()


def codes(sentence: str, source: str) -> list[str]:
    return [d.code for d in rw.doubts(sentence, [source], CFG)]


@pytest.mark.parametrize(
    ("source", "sentence", "kind"),
    [
        # 원문은 같은 이름씨에 다른 수를 적었다
        ("막힘은 일곱 역에서 났다.", "막힘은 세 역에서 났다.", "number"),
        ("막힘은 7개 역에서 났다.", "막힘은 세 역에서 났다.", "number"),
        ("막힘은 역 7곳에서 났다.", "막힘은 세 역에서 났다.", "number"),
        ("막힘은 일곱 역에서 났다.", "막힘은 한 역에서 났다.", "number"),
        ("전표 일곱 장을 보았다.", "전표 세 장을 보았다.", "number"),
        ("일곱 상자를 샀다.", "세 상자를 샀다.", "number"),
        ("일곱 자리가 비었다.", "세 자리가 비었다.", "number"),
        ("일곱 병을 썼다.", "세 병을 썼다.", "number"),
        ("일곱 권을 냈다.", "세 권을 냈다.", "number"),
        # 수가 서로 바뀌었다
        ("일곱 역과 세 노선을 보았다.", "세 역과 일곱 노선을 보았다.", "number"),
        # 원문에 그 수가 없다
        ("막힘은 역에서 났다.", "막힘은 세 역에서 났다.", "count"),
        ("막힘은 역에서 났다. 문 고장은 2건이다.", "막힘은 두 역에서 났다.", "count"),
        ("시험은 역사, 선로, 차량에서 하였다.", "시험은 네 분야에서 하였다.", "count"),
        # 원문이 그만큼 늘어놓았다
        ("시험은 역사, 선로, 차량에서 하였다.", "시험은 세 분야에서 하였다.", "counted"),
        ("새 방식과 기존 방식을 견주었다.", "두 방식을 견주었다.", "counted"),
        # 원문과 같다
        ("막힘은 역 3곳에서 났다.", "막힘은 세 역에서 났다.", None),
        ("막힘이 나타난 역은 3곳이다.", "막힘은 세 역에서 났다.", None),
        ("막힘은 3개 역에서 났다.", "막힘은 세 역에서 났다.", None),
        ("전국 7개 노선 중 2개에서 났다.", "두 노선에서 났다.", None),
        ("화분을 스무 창가에 두었다.", "스무 창가 가운데 하나다.", None),
        # 수가 아니거나 차례·스스로 늘어놓은 것
        ("막힘은 역에서 났다.", "점검을 한 역은 늘었다.", None),
        ("열 손실이 있다.", "열 손실이 컸다.", None),
        ("사람이 모두 보았다.", "한 사람도 빠지지 않았다.", None),
        ("마찰은 마른 날 0.35였다.", "마찰은 0.35였으나 낮아졌다.", None),
        ("항목을 나누었다.", "세 항목, 곧 문, 벽, 바닥으로 나누었다.", None),
    ],
)
def test_a_number_on_a_bare_noun(source, sentence, kind):
    found = counted_nouns.odd(sentence, [source])
    assert (found and found[0]) == kind
    if kind:
        assert kind in codes(sentence, source)
        assert rw.sentence_problem(sentence, [source]) is None  # 버리지 않는다


def test_only_the_weak_count_can_be_cleared_by_the_comparing_ai():
    assert "count" in UNSURE and "count" in report_compare.LOOK_FOR
    assert not {"counted", "number", "computed", "extreme", "plan_name"} & UNSURE


@pytest.mark.parametrize(
    ("source", "sentence", "told"),
    [
        ("누수 건수는 겨울에 늘었다.", "누수 건수는 최고값을 기록하였다.", True),
        ("누수 건수는 47건이었다.", "누수 건수의 최고치는 47건이었다.", True),
        ("누수 건수는 겨울에 가장 많았다.", "누수 건수는 겨울에 최고값을 기록하였다.", False),
        ("승강기는 15명까지 탈 수 있다.", "승강기에는 최대 15명이 탈 수 있다.", False),
    ],
)
def test_a_top_value_the_source_does_not_tell_is_always_marked(source, sentence, told):
    assert rw.sentence_problem(sentence, [source]) is None
    assert ("extreme" in codes(sentence, source)) is told


@pytest.mark.parametrize(
    ("source", "sentence"),
    [
        ("작업자의 35%가 소음을 호소하였다.", "작업자의 3분의 1 이상이 다쳤다."),
        ("소음을 호소한 비율은 35%였다.", "3분의 1 이상이 다쳤다."),
        ("비용은 200만 원에서 600만 원으로 올랐다.", "사고가 3배로 늘었다."),
        ("하루 90개를 썼다.", "한 해에 180개를 썼다."),  # 주기가 다른 수의 셈
        ("막힘은 하루 90건, 한 달 60건이었다.", "막힘은 모두 150건이었다."),
        ("막힘은 하루 90건, 한 달 60건이었다.", "막힘은 하루 30건 줄었다."),
    ],
)
def test_a_value_computed_for_another_thing_is_dropped(source, sentence):
    assert rw.sentence_problem(sentence, [source]) == "number"


@pytest.mark.parametrize(
    ("source", "sentence", "unsure"),
    [
        ("작업자의 35%가 소음을 호소하였다.", "작업자의 3분의 1 이상이 소음을 호소하였다.", False),
        ("작업자의 35%가 소음을 호소하였다.", "작업자의 3분의 1 이상이 소음으로 쉬었다.", True),
        ("비용은 200만 원에서 600만 원으로 올랐다.", "비용이 3배로 늘었다.", False),
        ("조사한 18곳 가운데 11곳이 막혀 있었다.", "막힌 곳은 18곳의 61%였다.", False),
    ],
)
def test_a_value_computed_for_an_unclear_thing_says_so(source, sentence, unsure):
    assert rw.sentence_problem(sentence, [source]) is None
    [doubt] = [d for d in rw.doubts(sentence, [source], CFG) if d.code == "computed"]
    assert ("무엇의 값인지" in report_checks.reason([doubt])) is unsure


def test_every_computed_value_is_told():
    source = "작업자 50명 중 32명이 편하다고 하였고 10명은 불편하다고 하였다."
    found = rw.doubts("작업자의 64%가 편하다고, 20%가 불편하다고 답하였다.", [source], CFG)
    [doubt] = [d for d in found if d.code == "computed"]
    assert "64%" in doubt.mine and "20%" in doubt.mine


def test_a_computed_value_does_not_hide_another_mark():
    source = "안내 화면 120대 중 42대가 꺼져 있었다. 온도가 30도를 넘으면 꺼진다."
    found = codes("안내 화면의 35%가 꺼져 있었고, 온도가 30도 이하이면 꺼진다.", source)
    assert "computed" in found and "bound" in found


def test_numbers_and_negation_come_first_and_the_rest_are_counted():
    found = [Doubt(c, "글") for c in ("scope", "far", "negation", "number")]
    said = report_checks.reason(found)
    assert DOUBTS["number"] in said and DOUBTS["negation"] in said
    assert DOUBTS["scope"] not in said and said.endswith("그 밖에 2가지가 더 있습니다.")
    assert "그 밖에" not in report_checks.reason(found[:2])
    # 본문의 까닭을 이어받아도 수를 잃지 않고 한 번만 말한다
    label = said.removeprefix(LOOK).strip()
    again = report_checks.reason([Doubt("scope", "글"), Doubt("carried", "글", label=label)])
    assert again.count("그 밖에") == 1 and again.endswith("그 밖에 2가지가 더 있습니다.")
    assert again.index(DOUBTS["number"]) < again.index(DOUBTS["scope"])


@pytest.mark.parametrize(
    ("source", "sentence"),
    [
        ("시설의 점검을 해마다 한다.", "스마트점검 계획을 세웠다."),
        ("시설의 점검을 해마다 한다.", "푸른시설 전략에 따라 점검한다."),
    ],
)
def test_a_plan_name_not_in_the_source_is_never_quiet(source, sentence):
    dropped = rw.sentence_problem(sentence, [source]) is not None
    assert dropped or "plan_name" in codes(sentence, source)
    assert "plan_name" not in codes(sentence, sentence)


def test_a_price_written_with_places_is_kept_and_marked():
    assert rw.sentence_problem("표값은 1천2백 원이다.", ["표값은 1200원이다."]) is None
    assert codes("표값은 1천2백 원이다.", "표값은 1200원이다.") == ["written"]
    assert rw.sentence_problem("표값은 1,300원이다.", ["표값은 1천2백 원이다."]) == "number"


@pytest.mark.parametrize(
    ("text", "units"),
    [
        ("그는 두 일을 맡았다.", []),
        ("세 분을 모셨다.", []),
        ("두 종전의 방식", []),
        ("두 종 전에 견주었다.", ["종"]),
    ],
)
def test_ordinary_words_are_not_read_as_units(text, units):
    assert [m.unit for m in number_words.measures(text)] == units


def test_digits_on_a_bare_noun_not_in_the_source_are_dropped_as_before():
    source = "막힘은 네 구간에서 났다."
    assert counted_nouns.odd("막힘은 3구간에서 났다.", [source])[0] == "number"
    assert rw.sentence_problem("막힘은 3구간에서 났다.", [source]) == "number"
