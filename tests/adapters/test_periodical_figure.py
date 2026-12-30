"""'한눈에' 와 핵심 기사의 큰 숫자 — 크게 찍을 글과 작게 찍을 단위."""

import pytest

from rra.adapters.rendering._periodical_text import figure
from rra.domain.models.periodical_content import BigFigure
from rra.domain.models.periodical_diagram import Measure


@pytest.mark.parametrize(
    ("value", "unit", "shown"),
    [
        ("2.5조", "원", ("2.5", "조원")),
        ("300", "건", ("300", "건")),
        ("약 40", "km", ("약 40", "km")),
        ("3조 5,000억", "원", ("3조 5,000억", "원")),  # 나누면 뜻이 달라진다
    ],
)
def test_the_magnitude_goes_with_the_unit(value, unit, shown):
    assert figure(BigFigure(measure=Measure(value=value, unit=unit))) == shown
    assert figure(BigFigure(word="점검")) == ("점검", "")
