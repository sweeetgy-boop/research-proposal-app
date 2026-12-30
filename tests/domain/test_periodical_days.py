"""앞일로 적은 날 — 이 호의 기간 안이면 다시 보게 한다. 글은 지어낸 것이다."""

from datetime import date

import pytest

from rra.domain.models.periodical import SourceDate
from rra.domain.rules.periodical_days import due
from rra.domain.rules.periodical_period import period_of
from tests.periodical_ai import item

WEEK = period_of("weekly", date(2027, 1, 5))  # 1월 4일~10일


def told(text: str, published=date(2027, 1, 5), period=WEEK) -> list[str]:
    when = SourceDate(raw=str(published), value=published, precision="day")
    return [said for _, said in due([item(1, "", published=when)], {"n1": text}, period)]


@pytest.mark.parametrize(
    "text",
    [
        "가상부는 새 기준을 7일 고시한다고 밝혔다.",
        "가상공사는 7일부터 새 방식을 시행한다.",
        "설명회는 1월 7일 가상 회관에서 개최할 예정이다.",
        "2027년 1월 7일 개통하기로 했다.",
        "가상공사는 7일 설명회를 연다.",
        "새 기준은 2027. 1. 7. 시행한다.",
        "새 기준을 7일 시행합니다.",
        "설명회가 7일 개최됩니다.",
        "7일 안전 기준을 시행한다.",
        "7일 후속 대책을 시행한다.",
    ],
)
def test_a_coming_day_inside_the_week_is_told(text):
    assert len(told(text)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "가상부는 새 기준을 7일 고시했다.",
        "가상부는 7일 이같이 밝혔다.",
        "가상공사는 12일 새 방식을 시행한다.",
        "3일 개통한다.",  # 발표한 날보다 앞이면 다음 달이다
        "7일 이내에 새 방식을 시행한다.",
        "7일 안에 새 방식을 시행한다.",
        "7일 뒤 새 방식을 시행한다.",
        "7일 후 새 방식을 시행한다.",
        "7일마다 점검을 실시한다.",
        "7일 이같이 밝히고 새 방식을 시행한다.",
        "7일 이같이 발표하고 새 방식을 시행한다.",
        "7일 가상 회관에서 밝히고 새 방식을 시행한다.",
        "7일 고시 예정이다.",
        "새 기준은 2027. 2. 7. 시행한다.",
        "7일간 새 방식을 시행한다.",
        "39일 시행한다. 2월 30일 시행한다.",
        "7일 발표했다. 새 방식을 시행한다.",
    ],
)
def test_other_days_are_not(text):
    assert told(text) == []


def test_every_sentence_is_told():
    assert told("7일 새 기준을 고시한다. 새 방식은 8일 시행한다.") == [
        "7일 새 기준을 고시한다", "8일 시행한다",
    ]  # fmt: skip


def test_a_day_before_the_item_was_published_is_not_coming():
    assert not told("새 기준은 1월 5일 시행한다.", date(2027, 1, 8))
    assert told("새 기준은 1월 8일 시행한다.", date(2027, 1, 8))


def test_a_day_across_the_turn_of_the_year():
    assert told("다음 달 준비를 마치고 1월 7일 개통한다.", date(2026, 12, 29))
    assert told("7일 개통한다.", date(2026, 12, 29))
    assert not told("12월 7일 개통한다.", date(2026, 12, 29))
    assert due([item(1, "")], {}, WEEK) == []
