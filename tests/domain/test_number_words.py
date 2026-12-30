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
