import pytest

from rra.domain.models.llm_price import ImagePrice, PriceTable, TokenPrice
from rra.domain.rules.llm_price import image_cost, text_cost

TABLE = PriceTable(
    models={"known": TokenPrice(input=4, output=20)}, unknown=TokenPrice(input=10, output=50)
)
IMAGE = ImagePrice(input=1.5, image=30, text=7.5, estimate_usd=0.07)


def cost(model="known", usage=None, chars=1000, max_tokens=2000):
    return text_cost(TABLE, model, usage or {}, chars=chars, max_tokens=max_tokens)


def test_known_model_and_usage():
    got = cost(usage={"prompt_tokens": 1_000_000, "completion_tokens": 100_000})
    assert got.usd == pytest.approx(6) and not got.estimated


def test_thinking_counted_only_in_the_total_is_charged():
    usage = {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 1150}
    assert cost(usage=usage).usd == pytest.approx((100 * 4 + 1050 * 20) / 1e6)


def test_unknown_model_is_dearer_and_marked():
    usage = {"prompt_tokens": 100, "completion_tokens": 50}
    assert cost("new", usage).usd > cost(usage=usage).usd
    assert cost("new", usage).estimated


@pytest.mark.parametrize("usage", [{}, {"prompt_tokens": 5}, {"prompt_tokens": -1}, {"x": "y"}])
def test_missing_usage_is_estimated_to_the_limit(usage):
    got = cost(usage=usage)
    assert got.estimated and got.usd >= 2000 * 20 / 1e6


def test_image():
    usage = {"promptTokenCount": 2395, "candidatesTokenCount": 1680, "thoughtsTokenCount": 538}
    got = image_cost(IMAGE, usage)
    assert got.usd == pytest.approx(0.058, abs=0.001) and not got.estimated
    assert image_cost(IMAGE, {}) == (0.07, True)
    assert image_cost(IMAGE, {"promptTokenCount": 10, "candidatesTokenCount": 0}).estimated
