"""비용 재기 — 다시 보낸 것과 답 없이 끊긴 것까지, 부른 자리마다 따로."""

import asyncio

import httpx
import pytest

from rra.adapters.llm.cost_meter import LLMCostMeter
from rra.adapters.llm.errors import LLMError, LLMResponseInvalid, LLMStalled
from rra.adapters.llm.openai_compat import OpenAICompatLLM, RetryPolicy
from rra.application.ports.llm_cost import LLMCostMeterPort
from rra.domain.models.llm_price import PriceTable, TokenPrice

METER = LLMCostMeter(PriceTable(models={"m": TokenPrice(input=4, output=20)}))
USAGE = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100}
ONE = (1000 * 4 + 100 * 20) / 1e6


def ok(content="답", usage=USAGE):
    choice = {"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
    return httpx.Response(200, json={"choices": [choice], "usage": usage})


async def no_sleep(_):
    return None


def llm(handler, provider="gemini", **kw):
    host = "127.0.0.1:1" if provider == "mlx" else "ai.example.org"
    scheme = "http" if provider == "mlx" else "https"
    kw.setdefault("retry", RetryPolicy(attempts=2))
    return OpenAICompatLLM(
        f"{scheme}://{host}/v1", "m", provider=provider, api_key="k",
        allowed_hosts=["ai.example.org"], transport=httpx.MockTransport(handler),
        sleep=no_sleep, max_tokens=500, **kw,
    )  # fmt: skip


async def test_counts_each_answer():
    assert isinstance(METER, LLMCostMeterPort)
    model = llm(lambda r: ok())
    with METER.measure() as tally:
        await model.complete("가")
        await model.complete("나")
    await model.complete("재지 않는 자리")
    assert tally.usd == pytest.approx(2 * ONE)
    assert (tally.calls, tally.estimated) == (2, 0)


async def test_a_timed_out_try_is_estimated_and_the_retry_is_added():
    tries = []

    def handler(request):
        tries.append(1)
        if len(tries) == 1:
            raise httpx.ReadTimeout("late", request=request)
        return ok()

    with METER.measure() as tally:
        await llm(handler).complete("가")
    assert (tally.calls, tally.estimated) == (2, 1)
    assert tally.usd > ONE + 500 * 20 / 1e6


async def test_cancelled_call_is_kept():
    started = asyncio.Event()

    async def handler(request):
        started.set()
        await asyncio.sleep(30)

    seen = []

    async def work():
        with METER.measure() as tally:
            seen.append(tally)
            await llm(handler).complete("가")

    task = asyncio.create_task(work())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert seen[0].estimated == 1 and seen[0].usd > 0


async def test_a_local_model_costs_nothing():
    with METER.measure() as tally:
        await llm(lambda r: ok(), provider="mlx").complete("가")
    assert (tally.usd, tally.calls) == (0, 0)


async def test_two_places_at_once_do_not_mix():
    model = llm(lambda r: ok())

    async def work(n):
        with METER.measure() as tally:
            for _ in range(n):
                await model.complete("가")
                await asyncio.sleep(0)
        return tally.calls

    assert await asyncio.gather(work(1), work(3)) == [1, 3]


async def test_calls_stopped_by_the_wait_limit_are_estimated():
    async def slow(request):
        await asyncio.sleep(30)

    with METER.measure() as tally:
        with pytest.raises(LLMStalled):
            await llm(slow, stall_seconds=0.02, stall_retries=1).complete("가")
    assert (tally.calls, tally.estimated) == (2, 2)
    assert tally.usd > 2 * 500 * 20 / 1e6


@pytest.mark.parametrize(
    ("error", "paid"),
    [
        (httpx.ReadError, 2),
        (httpx.RemoteProtocolError, 2),
        (httpx.ConnectError, 0),  # 보내지 못했다
        (httpx.ConnectTimeout, 0),
    ],
)
async def test_a_line_cut_while_reading_is_estimated(error, paid):
    def handler(request):
        raise error("cut", request=request)

    with METER.measure() as tally:
        with pytest.raises(LLMError):
            await llm(handler).complete("가")
    assert (tally.calls, tally.estimated) == (paid, paid)


async def test_an_answer_that_is_not_json_is_estimated():
    with METER.measure() as tally:
        with pytest.raises(LLMResponseInvalid):
            await llm(lambda r: httpx.Response(200, text="<html>")).complete("가")
    assert (tally.calls, tally.estimated) == (1, 1) and tally.usd > 0
