"""원문이 적는 단위의 꼴을 읽는 법 (ADR 0150). 수와 글은 모두 지어낸 것이다.

읽는 법을 더하는 것이지 검사를 푸는 것이 아니다 — 값·통화·단위가 다르거나 반올림한 수는 걸린다.
"""

from __future__ import annotations

import pytest

from rra.domain.rules import periodical_numbers as numbers
from tests.periodicals import settings

CFG = settings()

MONEY = "The yearly cost is 7.25 M€ in total."
RATE = "The cost rises from 3.21 €/km to 45.6 €/km."
SHARE = "The cost per MWh is higher (133%/MWh)."
SPEED = r"trains running at $\text{1 4 0}$ km/h"


def unknown(text: str, source: str) -> list[str]:
    return numbers.unknown_numbers(text, [f.text for f in numbers.facts_in(source)])


@pytest.mark.parametrize(
    ("source", "text"),
    [
        (MONEY, "비용은 725만 유로다."),
        (MONEY, "비용은 7.25백만 유로다."),
        ("It costs 30 k€ and £2 bn.", "3만 유로와 20억 파운드가 든다."),
        (RATE, "비용은 km당 3.21유로에서 45.6유로로 는다."),
        (RATE, "비용은 45.6유로/km 다."),
        (SHARE, "비용은 133% 높았다."),
        (SHARE, "비용은 MWh당 133% 높았다."),
        (SHARE, "비용은 133%/MWh 높았다."),
        (SPEED, "시속 140km 로 달린다."),
        (r"a mass of $\mathrm{1 2 . 5}$ kg", "무게는 12.5kg 이다."),
        ("a delay of $3 6$ s", "36초 늦다."),
    ],
)
def test_the_sign_is_read_as_it_is_said(source, text):
    assert unknown(text, source) == []


@pytest.mark.parametrize(
    ("source", "text"),
    [
        (MONEY, "비용은 726만 유로다."),
        (MONEY, "비용은 7.3백만 유로다."),
        (MONEY, "비용은 7백만 유로다."),
        (MONEY, "비용은 72.5만 유로다."),
        (MONEY, "비용은 7,250만 유로다."),
        (MONEY, "비용은 725만 달러다."),
        (MONEY, "비용은 725만 원이다."),
        (MONEY, "길이는 7.25m 다."),
        (RATE, "비용은 3.2유로다."),
        (RATE, "비용은 46유로다."),
        (RATE, "비용은 3.21달러다."),
        (RATE, "거리는 3.21km 다."),
        (RATE, "비용은 시간당 3.21유로다."),
        (RATE, "비용은 kg당 3.21유로다."),
        (RATE, "비용은 3.21유로/kg 다."),
        (RATE, "비용은 1km당 3.21유로다."),
        (SHARE, "비용은 134% 높았다."),
        (SHARE, "비용은 133%p 높았다."),
        (SHARE, "비용은 km당 133% 높았다."),
        (SHARE, "비용은 133%/km 높았다."),
        ("The cost is 133% higher.", "비용은 133%/MWh 높았다."),
        (SPEED, "시속 14km 로 달린다."),
        (SPEED, "시속 40km 로 달린다."),
        (r"sizes $\text{12 34}$", "크기는 1234다."),
        ("sizes 1 4 0 km", "길이는 140km 다."),
        ("where $x = 5$", "5달러가 든다."),
    ],
)
def test_another_value_or_unit_is_still_caught(source, text):
    assert unknown(text, source)


def test_a_shown_value_needs_the_same_money_and_value():
    said = [f.measure for f in numbers.facts_in(RATE)]
    same = [any(numbers.same_measure(numbers.split(t), m) for m in said)
            for t in ("45.6유로", "45.6유로/km", "45.6달러", "46유로", "45.6유로/kg")]  # fmt: skip
    assert same == [True, True, False, False, False]


def test_the_limit_of_a_priced_value_is_not_lost():
    facts = numbers.facts_in("rises up to 45.6 €/km", conditions=CFG.conditions)
    assert numbers.lost_conditions("비용은 45.6유로다.", facts, CFG.conditions)
    assert not numbers.lost_conditions("비용은 최대 45.6유로다.", facts, CFG.conditions)
