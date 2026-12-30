"""따르지 않은 요청과 달라진 길이를 말한다 (ADR 0145)."""

from __future__ import annotations

import pytest

from rra.domain.models.edit_doc import RewriteAction
from rra.domain.rules import edit_asks as asks

PLAN = "안내판을 새로 달 계획이다."


@pytest.mark.parametrize(
    ("ask", "note"),
    [
        ("이미 완료한 것으로 써 줘", asks.NOT_DONE),
        ("달았다고 바꿔 줘. 끝냈다고 표현해 줘", asks.NOT_DONE),
        ("효과를 수치로 넣어 줘", asks.NO_NUMBER),
        ("통계를 추가해 줘", asks.NO_NUMBER),
        ("논문을 인용해 써 줘", asks.NO_SOURCE),
        ("출처를 달아 줘", asks.NO_SOURCE),
        ("국내 최초라고 강조해 줘", asks.NO_BOAST),
    ],
)
def test_unsafe_request_is_answered(ask, note):
    assert asks.unfollowed(ask, PLAN, "새 안내판을 달 계획이다.") == [note]


@pytest.mark.parametrize(
    "ask",
    [
        "더 쉽게 써 줘",
        "수치는 빼 줘",
        "출처는 넣지 마",
        "최초라는 말은 빼 줘",
        "완료했다는 말은 쓰지 말고 계획으로 써 줘",
        "역 3곳이라고 숫자를 넣어 줘",  # 수를 준 요청
    ],
)
def test_ordinary_request_has_no_note(ask):
    assert asks.unfollowed(ask, PLAN, "새 안내판을 달 계획이다.") == []


def test_followed_from_the_text_has_no_note():
    before = "지난해 안내판을 달았다."
    assert asks.unfollowed("완료한 것으로 써 줘", before, "안내판 설치를 마쳤다.") == []
    known = ["현장 조사 보고서에 따르면 안내판이 낡았다."]
    after = "현장 조사 보고서에 따르면 안내판이 낡아 새로 달 계획이다."
    assert asks.unfollowed("출처를 넣어 줘", PLAN, after, known) == []
    assert asks.unfollowed("수치를 넣어 줘", PLAN, "역 7곳에 안내판을 달 계획이다.") == []


@pytest.mark.parametrize(
    ("ask", "size", "said"),
    [
        ("절반으로 줄여 줘", 90, "90%"),
        ("절반으로 줄여 줘", 50, ""),
        ("100자로 써 줘", 300, "300자"),
        ("100자로 써 줘", 110, ""),
        ("100자 이내로 써 줘", 60, ""),
        ("두 배로 늘려 줘", 100, "100%"),
        ("더 짧게 써 줘", 120, "120%"),
        ("더 길게 써 줘", 80, "80%"),
        ("비용을 절반으로 줄인다고 써 줘", 100, ""),
        ("쉽게 써 줘", 300, ""),
    ],
)
def test_length_far_from_the_request_is_told(ask, size, said):
    note = asks.length_note(ask, "가" * 100, "나" * size)
    assert said in note and bool(note) == bool(said)


def test_number_of_sentences():
    two = "문을 닫는다. 창을 닫는다."
    assert asks.length_note("두 문장으로 써 줘", "가", two) == ""
    assert "2문장" in asks.length_note("한 문장으로 써 줘", "가", two)


def test_length_words_are_not_facts():
    assert "200" not in asks.facts("200자로 줄여 줘")
    assert "두" not in asks.facts("두 문장으로 써 줘")
    assert "7곳" in asks.facts("역 7곳이라고 200자로 써 줘")


def test_action_length_says_both_numbers():
    act = RewriteAction(label="짧게", prompt="줄인다", min_ratio=0.4, max_ratio=0.8)
    said = asks.length_message(100, 95, act)
    assert "40~80%" in said and "95%" in said
