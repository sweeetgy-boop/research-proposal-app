"""원문과 다르게 적은 것 — 확실한 것과 의심 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.domain.rules import report_checks as rc


def found(sentence: str, *source: str) -> dict[str, bool]:
    return {d.code: d.sure for d in rc.doubts(sentence, source)}


@pytest.mark.parametrize(
    ("sentence", "source"),
    [
        # 같은 일을 다른 말로 부정했다
        ("벽의 두께는 측정하지 않았다.", "벽의 두께를 재지는 않았다."),
        ("상자가 넘어지는 사고는 발생하지 않았다.", "상자가 넘어지는 사고는 한 번도 없었다."),
        ("두 기록의 날짜는 서로 일치하지 않는다.", "두 기록의 날짜는 서로 맞지 않는다."),
        ("그 이전의 기록은 존재하지 않는다.", "그 이전에는 적어 둔 기록이 없다."),
        # 절이 달리 나뉘었을 뿐 부정은 그대로다
        ("창고 여덟 곳을 조사한 결과, 새는 곳은 없었다.", "여덟 곳을 조사했으나 새는 곳은 없었다."),
        # "~만" 이라는 말은 부정이 아니다
        ("상자의 40%만 제때 도착했다.", "상자의 40%밖에 제때 도착하지 못했다."),
        ("제때 도착한 상자는 40%에 지나지 않았다.", "제때 도착한 상자는 40%뿐이었다."),
    ],
)  # fmt: skip
def test_the_same_denial_in_other_words_is_not_marked(sentence, source):
    assert "negation" not in found(sentence, source)


@pytest.mark.parametrize(
    ("sentence", "source"),
    [
        ("새 상자는 젖어도 찢어지지 않았다.", "새 상자는 젖으면 쉽게 찢어졌다."),
        ("새 상자는 물에 젖는다.", "새 상자는 물에 젖지 않는다."),
        ("효과가 있다고 보기 어렵다.", "효과가 있다고 볼 수 있다."),
        ("저울의 눈금이 틀렸다는 증거가 있었다.", "저울의 눈금이 틀렸다는 증거가 없었다."),
    ],
)
def test_a_denial_added_or_lost_is_sure(sentence, source):
    assert found(sentence, source).get("negation") is True


@pytest.mark.parametrize(
    ("sentence", "source"),
    [
        ("30kg을 넘는 상자는 따로 둔다.", "30kg을 초과하는 상자는 따로 둔다."),
        ("상자는 2주 안에 옮긴다.", "상자는 2주 이내에 옮긴다."),
        ("상자는 세 해 동안 쌓였다.", "상자는 3년 동안 쌓였다."),
        ("상자는 3년 동안 쌓였다.", "상자는 세 해 동안 쌓였다."),
        ("한 시간에 30개를 나른다.", "시간당 30개를 나른다."),
        ("시간당 30개를 나른다.", "한 시간에 30개를 나른다."),
    ],
)
def test_the_same_number_or_condition_in_other_words(sentence, source):
    assert not [d for d in rc.doubts(sentence, [source]) if d.sure]


@pytest.mark.parametrize("mine", ["30kg을 넘게", "30kg을 초과하여"])
def test_over_is_not_at_least(mine):
    assert found(f"상자에 {mine} 실었다.", "상자에 30kg 이상 실었다.").get("bound") is True


@pytest.mark.parametrize(
    ("sentence", "hangs"),
    [
        ("이러한 경향은 봄에 뚜렷했다.", True),
        ("그 결과 상자가 줄었다.", True),
        ("새 상자는 이보다 무거웠다.", True),
        ("상자가 젖으면 찢어졌고 이러한 일은 봄에 잦았다.", False),
        ("이 상자는 무겁다.", False),
    ],
)
def test_a_pointing_word_must_be_answered_in_its_sentence(sentence, hangs):
    assert rc.dangling(sentence) is hangs


def test_words_that_deny_without_saying_so_are_only_suspected():
    assert found("겨울에는 분수를 틀지 않는다.", "겨울에는 분수의 물을 멈춘다.") == {
        "negation": False
    }


@pytest.mark.parametrize(
    ("sentence", "source", "code"),
    [
        ("창고 문은 2028년부터 닫는다.", "창고 문은 2028년까지 닫는다.", "bound"),
        ("상자는 30kg 이하만 싣는다.", "상자는 30kg 이상만 싣는다.", "bound"),
        ("상자 52개가 도착했다.", "상자 45개가 도착했다.", "number"),
    ],
)
def test_numbers_and_their_conditions_are_sure(sentence, source, code):
    assert found(sentence, source).get(code) is True


@pytest.mark.parametrize("code", sorted(rc.UNSURE))
def test_shapes_of_speech_are_never_sure(code):
    [d] = rc.settled([rc.Doubt(code)])
    assert not d.sure and code in rc.DOUBTS


def test_the_sure_one_comes_first():
    pair, number = rc.Doubt("pair"), rc.Doubt("number")
    maybe, sure = rc.Doubt("negation", "가", sure=False), rc.Doubt("negation", "나")
    assert [d.code for d in rc.settled([pair, number])] == ["number", "pair"]
    assert rc.settled([maybe, sure]) == [sure]


# ── 원문에 없는 제안 ─────────────────────────────────────────
@pytest.mark.parametrize(
    "sentence",
    [
        "젖은 상자는 따로 둘 필요가 있다.",
        "젖은 상자는 따로 두어야 한다.",
        "젖은 상자는 따로 두는 것이 바람직하다.",
    ],
)
def test_a_proposal_the_source_does_not_make_is_told(sentence):
    assert found(sentence, "젖은 상자는 쉽게 찢어졌다.").get("advice") is True
    assert "advice" not in found(sentence, "젖은 상자는 따로 두는 것이 바람직하다고 보았다.")


def test_a_rule_told_as_a_duty_is_not_a_proposal():
    source = "상자는 달마다 한 번 세도록 정해져 있다."
    assert "advice" not in found("상자는 달마다 한 번 세어야 한다.", source)


# ── 두 자료의 섞임 ───────────────────────────────────────────
TWO = {
    "src1": ["온실 토마토는 물을 줄여도 잘 자랐다."],
    "src2": ["노지 고추 40포기를 석 주 동안 재었다."],
}


def test_words_of_two_sources_in_one_clause_are_suspected():
    d = rc.mixed("온실 토마토 40포기는 물을 줄여도 잘 자랐다.", TWO)
    assert d is not None and d.code == "mixed" and not d.sure


@pytest.mark.parametrize(
    "sentence",
    ["온실 토마토는 물을 줄여도 잘 자랐고, 노지 고추는 40포기를 재었다.", "토마토는 잘 자랐다."],
)
def test_two_sources_side_by_side_are_not_mixed(sentence):
    assert rc.mixed(sentence, TWO) is None


def test_one_source_is_never_mixed():
    assert rc.mixed("온실 토마토 40포기", {"src1": [*TWO["src1"], *TWO["src2"]]}) is None


def test_another_number_of_years_is_still_a_doubt():
    for mine, theirs in (("세 해", "5년"), ("3년", "다섯 해")):
        assert found(f"상자는 {mine} 동안 쌓였다.", f"상자는 {theirs} 동안 쌓였다.")["number"]


@pytest.mark.parametrize(
    ("source", "text", "code"),
    [
        ("막힘은 30곳에서 나타났다.", "막힘은 30곳도 넘는 배수로에서 나타났다.", "bound"),
        ("막힘은 30곳에서 나타났다.", "막힘은 30곳이나 넘는 배수로에서 나타났다.", "bound"),
        ("막힘은 30곳에서 나타났다.", "막힘은 30곳을 훌쩍 넘는 곳에서 나타났다.", "bound"),
        ("막힘은 30곳에서 나타났다.", "막힘은 30곳이 채 안 되는 곳에서 나타났다.", "bound"),
        ("막힘은 5년 뒤에 나타났다.", "막힘은 5년 전이었다.", "bound"),
        ("막힘은 배수로에서 나타났다.", "막힘은 배수로에서만은 나타났다.", "scope"),
        ("막힘은 배수로에서 나타났다.", "막힘은 배수로에서조차도 나타났다.", "scope"),
        ("막힘은 가을이 봄보다 많았다.", "막힘은 봄이 가을보다는 많았다.", "compare"),
        ("막힘은 가을이 봄에 비해 많았다.", "막힘은 봄이 가을에 비해서는 많았다.", "compare"),
        ("막힘은 30곳 중에서 5곳이다.", "막힘은 30곳이다.", "pair"),
        ("막힘은 줄었다.", "막힘은 줄지만은 않았다.", "negation"),
        ("막힘은 줄었다.", "막힘은 줄지조차 않았다.", "negation"),
    ],
)
def test_stacked_particles_do_not_hide_what_changed(source, text, code):
    assert code in {d.code for d in rc.doubts(text, [source])}


@pytest.mark.parametrize(
    ("source", "text"),
    [
        ("막힘은 30곳을 밑돌았다.", "막힘은 30곳이 안 되었다."),
        ("막힘은 30곳을 넘었다.", "막힘은 30곳도 넘었다."),
        ("시험은 5년 전에 하였다.", "시험은 5년 전이었다."),
    ],
)
def test_the_same_condition_with_other_particles_is_not_marked(source, text):
    assert "bound" not in {d.code for d in rc.doubts(text, [source])}


@pytest.mark.parametrize("ji", ["지", "지는", "지도", "지만은", "지조차", "지까지", "지마저"])
def test_what_is_denied_is_found_whatever_follows_ji(ji):
    assert set(rc._denied(f"막힘은 늘{ji} 않았다.")) == set(rc._denied("막힘은 늘지 않았다."))
