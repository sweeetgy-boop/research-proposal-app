"""말로 적은 수를 숫자로 읽기 (ADR 0137)."""

from __future__ import annotations

import pytest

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
    ).strip(",").split(","),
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
