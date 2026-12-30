"""말로 적은 수를 숫자로 읽기 (ADR 0137)."""

from __future__ import annotations

import pytest

from rra.domain.rules import edit_measures, report_checks
from rra.domain.rules import number_conflicts as nc
from rra.domain.rules import number_words as nw


@pytest.mark.parametrize(
    ("said", "want"),
    [
        ("세 해 동안", "3년"),
        ("열한 곳에서", "11곳"),
        ("네 해 반 동안", "4.5년"),
        ("두 시간 반이 걸렸다", "2.5시간"),
        ("한두 명이 섰다", "1~2명"),
        ("초당 4.5mm", "4.5mm/s"),
        ("초속 8미터", "8m/s"),
        ("시속 60km", "60km/h"),
        ("밤 11시", "23시"),
    ],
)
def test_the_same_number_in_words(said, want):
    def read(text: str) -> set:
        return {(m.value, m.unit, m.per) for m in nw.measures(text)}

    assert read(nw.plain(said)) == read(nw.plain(want)), nw.plain(said)


@pytest.mark.parametrize("said", ["한 해에 두 번", "이 분야의 연구", "두 개의 반", "50년 반복"])
def test_words_that_are_not_that_number_stay(said):
    assert nw.plain(said) == said or "0.5" not in nw.plain(said)


def test_positions_and_shown_are_those_of_the_text():
    text = "막힌 역은 열한 곳이고 나머지는 세 해째 비었다."
    for m in nw.measures(text):
        assert text[m.start : m.end] == m.shown
    assert "열한 곳" in [m.shown for m in nw.measures(text)]


@pytest.mark.parametrize(
    ("text", "value"),
    [("열한 곳이었다.", "11곳"), ("초당 4.5mm씩 닳았다.", "4.5mm/s"), ("세 해를 썼다.", "3년")],
)
def test_a_chosen_number_is_found_however_it_is_written(text, value):
    assert nc.has(text, value) and not nc.has(text, "9곳")


# 수로 시작하는 것처럼 보이는 보통 낱말 — 단위 뒤에 다른 말이 이어진다
_WORDS = [
    *(
        "세분화 백분율 열분해 만회하였다 만회를 구분 만족 백업 천장 일부 이상 삼각 사회 "
        "오류 육안 칠판 구간 십자 열차 열화 한계 두께 세척 네트워크 만일 천명 백미 십분 "
        "백신 일대 천연 세대 만년 오차 이층 삼면 사건 구조 팔각 "
    ).split(),
    *(
        "두 일정,세 분류,열 분석,두 건물,세 개선,한 대안,네 번호,두 대비,열 배출,"
        "열 회수,두 일을,세 분이,두 해석,한 층위,세 종단,두 배치,네 칸막이,열 개선,"
        "두 명칭,세 회사,"
    )
    .strip(",")
    .split(","),
]


@pytest.mark.parametrize("word", _WORDS)
def test_ordinary_words_are_not_numbers(word):
    text = f"이번 {word} 때문이다."
    assert nw.plain(text) == text and not nw.measures(text)


@pytest.mark.parametrize(
    ("said", "value", "unit"),
    [("두 건", 2, "건"), ("세 차례", 3, "회"), ("열 명", 10, "명"), ("만 회", 10000, "회"),
     ("백 명", 100, "명"), ("사십 건", 40, "건"), ("열두 대", 12, "대"), ("넉 달", 4, "month"),
     ("스무 개", 20, "개"), ("2분 10초", 130, "time"), ("1년 6개월", 18, "month")],
)  # fmt: skip
@pytest.mark.parametrize("tail", ["", "이", "을", "이었다", "에서", "까지", "만"])
def test_real_numbers_are_still_read(said, value, unit, tail):
    [m] = nw.measures(f"막힘은 {said}{tail} 나왔다.")
    assert (m.value, m.unit) == (value, unit) and m.shown == said


# ── 뒤에 무엇이 이어지든 수다 ────────────────────────────────
_MORE = "팀 종 쪽 가구 살 분기 단계 등급 량 세트 마리 켤레 그루 쌍".split()
_COUNTS = [
    *(
        "열한 " + u
        for u in "곳 명 시간 건 회 번 차례 대 개 달 해 칸 층 줄 개월 사람 가지 초".split()
    ),
    *("세 " + u for u in "곳 명 시간 건 회 번 차례 대 개 달 해 칸 층 줄 개월 사람 가지 초".split()),
    *("세 " + u for u in _MORE),
    *("열두 " + u for u in _MORE),
    *("삼십 " + u for u in _MORE),
    *("삼십 " + u for u in "곳 명 시간 건 회 대 개 개월 분 초 일 톤 미터 퍼센트 원".split()),
]
_JOSA = (
    "은 이 을 의 에 도 만 에서 에서의 에서만은 에게서 에라도 까지 까지만 까지였다 부터는 마다의"
    " 만이 만을 만으로는 만에야 만큼이나 보다도 처럼은 조차도 마저 밖에는 뿐이다 뿐이었으나 뿐이며"
    " 씩이나 씩이던 가량이 가량이므로 정도였으나 쯤이었고 이상이었다 이하로 이내였다 미만이라"
    " 짜리는 째다 들만 하고 커녕"
).split()
_COPULA = (
    "이다 이었다 이었으나 이었지만 이었는데 이었던 이었음을 이므로 이어서 이라는 이라서 이라도"
    " 이라면 이며 이면 이고 이나 이니까 이지만 이거나 이든 인데 인지 임을 입니다 이었습니다"
    " 이에요 이기도"
).split()
# 단위와 이어지면 다른 낱말이기도 한 꼴 — 수로 읽지 않는 까닭
_ALSO_A_WORD = {
    ("대", "이기도"): "대기도",
    ("초", "이기도"): "초기도",
    ("분기", "이기도"): "분기기도",
}


def _joined(count: str, tail: str) -> str:
    """받침이 없으면 "이다" 의 "이" 가 준다 — "세 차례였으나"·"세 개라서"."""
    if (ord(count[-1]) - 0xAC00) % 28 or tail not in _COPULA or tail[0] != "이":
        return count + tail
    return count + ("였" + tail[2:] if tail.startswith("이었") else tail[1:])


@pytest.mark.parametrize("count", _COUNTS)
def test_a_number_is_read_whatever_follows_it(count):
    [plain] = nw.measures(f"막힘은 {count} 나왔다.")
    for tail in [*_JOSA, *_COPULA]:
        if (count.split()[-1], tail) in _ALSO_A_WORD:
            continue
        text = f"막힘은 {_joined(count, tail)} 나왔다."
        assert [m.raw for m in nw.measures(text)] == [plain.raw], text


# 목록을 만들 때 생각하지 못한 꼴도 읽는가 — 아무 글자나 이어 붙인다
@pytest.mark.parametrize("tail", ["까지여서야", "이랬다", "쯤이려니", "께나", "이올시다", "뽕빵"])
@pytest.mark.parametrize("count", ["열한 곳", "서른 명", "다섯 시간", "삼십 건"])
def test_an_unknown_ending_does_not_hide_the_number(count, tail):
    assert nw.measures(f"막힘은 {count}{tail} 나왔다.")


@pytest.mark.parametrize(
    "text",
    ["두 개선안", "세 건축물", "열 배수구", "세 시간표", "두 대안에서", "세 번호이므로",
     "열 회전수", "두 해석이었으나", "세 층계뿐이다", "네 주제에서의", "세 달력까지",
     "두 줄기만이", "두 개인별",
     "백 건물이므로", "천 원칙이라는", "열대 지방에서", "열대야였다", "십 분의 일이다",
     "만원 열차였다", "세 분이었으나", "두 일이므로"],
)  # fmt: skip
def test_a_word_that_starts_like_a_unit_stays_a_word_in_any_form(text):
    assert not [m for m in nw.measures(f"이번 {text} 그렇다.") if m.unit != "분수"]


@pytest.mark.parametrize(
    ("said", "raw", "unit"),
    [("세 배로", 3, "배"), ("두 대로", 2, "대"), ("다섯 분 동안", 5, "time"),
     ("스무 일을", 20, "time"), ("백개가", 100, "개"), ("십분간", 10, "time"),
     ("삼십 회의", 30, ""), ("천 원가량", 1000, "원"), ("두 주일", 2, "time")],
)  # fmt: skip
def test_forms_that_were_missed(said, raw, unit):
    [m] = nw.measures(f"막힘은 {said} 나왔다.")
    assert (m.raw, m.unit) == (raw, unit)


@pytest.mark.parametrize("tail", ["이었다", "까지", "씩이나", "이므로"])
def test_half_is_kept_whatever_follows_it(tail):
    [m] = nw.measures(f"시험은 두 시간 반{tail} 걸렸다.")
    assert float(m.raw) == 2.5


# `edit_measures` 가 읽는 말로 적은 수(열까지)를 여기서 읽지 않는 것 — 까닭이 있는 것뿐이다
_LEFT_OUT = {
    "세대": "붙여 쓴 '세대' 는 사람의 한 대다",
    "두 대안": "'안에서' 가 아니라 대안이다",
    "두 대기": "'대이기' 보다 대기가 흔하다",
    "두 주기": "주기",
    "두 배기": "배기",
}


@pytest.mark.parametrize(
    "unit", "배 건 회 개소 개월 개 명 사람 대 곳 가지 번 차례 달 주 시간".split()
)
def test_nothing_that_was_read_before_is_lost_without_a_reason(unit):
    """전에는 `edit_measures` 가 읽은 것을 모두 견주었다 — 거르면서 잃은 것이 없는가."""
    for tail in ["", *_JOSA, *_COPULA, "안에서", "안팎이다", "전부터", "뒤에는", "중에서도"]:
        text = f"막힘은 {_joined(f'두 {unit}', tail)} 나왔다."
        if any(w in text for w in _LEFT_OUT):
            continue
        before = [m.raw for m in edit_measures.measures(text)]
        assert not before or [m.raw for m in nw.measures(text)] == before, text


@pytest.mark.parametrize("count", ["열한 곳", "서른 명", "다섯 시간", "두 차례", "삼십 건"])
@pytest.mark.parametrize("tail", [*_JOSA, *_COPULA])
def test_a_wrong_number_in_words_is_marked_whatever_follows_it(count, tail):
    source = f"막힘이 나타난 것은 일곱 {count.split()[-1]}이다."
    found = report_checks.doubts(f"막힘이 나타난 것은 {_joined(count, tail)} 그렇다.", [source])
    assert "number" in {d.code for d in found}


@pytest.mark.parametrize("unit", _MORE)
def test_a_wrong_count_of_these_is_marked_and_the_right_one_is_not(unit):
    def codes(text: str, source: str) -> set[str]:
        return {d.code for d in report_checks.doubts(text, [source])}

    text = f"막힘이 나타난 것은 세 {unit}이다."
    assert "number" in codes(text, f"막힘이 나타난 것은 일곱 {unit}이다.")
    digits = "3개 분기" if unit == "분기" else f"3{unit}"
    assert "number" not in codes(text, f"막힘이 나타난 것은 {digits}에서다.")


@pytest.mark.parametrize(
    "words",
    ["이 종", "그 쪽", "한 쪽", "한쪽", "양 쪽", "여러 종", "세종시", "세종대로", "이 팀",
     "그 가구", "세 종이컵", "네 종단", "두 종점", "두 팀장", "세 가구점", "열 살균기", "네 살림",
     "두 분기점", "열량", "만주", "백주", "이천 주민", "한 단계 높은", "한 등급 낮은", "두쌍둥이",
     "열 등급제"],
)  # fmt: skip
def test_words_that_look_like_these_counts_stay(words):
    assert not nw.measures(f"이번 {words} 나왔다.")


def test_two_quarters_are_not_the_second_quarter():
    text, second = "막힘은 두 분기 동안 나타났다.", "막힘은 2분기 동안 나타났다."
    assert "number" in {d.code for d in report_checks.doubts(text, [second])}


@pytest.mark.parametrize(
    ("said", "raw"), [("한 종류", 1), ("두 번째", 2), ("세 개년", 3), ("십층", 10), ("열종", 10)]
)
def test_other_counts_that_are_read(said, raw):
    assert [m.raw for m in nw.measures(f"이번 {said} 나왔다.")] == [raw]


@pytest.mark.parametrize("unit", ["번째", "개년"])
def test_these_units_are_the_same_in_words_and_digits(unit):
    found = report_checks.doubts(f"막힘은 세 {unit}이다.", [f"막힘은 3{unit}에서다."])
    assert "number" not in {d.code for d in found}
