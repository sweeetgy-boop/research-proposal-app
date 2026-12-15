"""원격 호출 대기 상한(stages.<단계>.wait, ADR 0089) — 넘으면 끊고 한 번 다시, 그래도면 LLMStalled.
429·5xx 의 종전 재시도와 따로 센다. 로컬 provider 에는 쓰지 않는다."""

import asyncio

import httpx
import pytest

from rra.adapters.llm.errors import LLMStalled, LLMTimeout
from rra.adapters.llm.openai_compat import OpenAICompatLLM, RetryPolicy
from rra.application.ports import Stalled
from rra.domain.rules import llm_status

REMOTE = "https://generativelanguage.googleapis.com/v1beta/openai/"
OK = {"choices": [{"message": {"content": "ok"}}]}


class SlowThenFast:
    """앞의 slow 번 요청은 오래 걸리고(끊긴다), 그 뒤는 바로 답한다."""

    def __init__(self, slow: int, delay: float = 5.0):
        self.slow = slow
        self.delay = delay
        self.sent = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent += 1
        if self.sent <= self.slow:
            await asyncio.sleep(self.delay)
        return httpx.Response(200, json=OK)


async def _noop(_s: float) -> None:
    return None


def _llm(handler, *, provider="gemini", base=REMOTE, **kw):
    return OpenAICompatLLM(
        base,
        "m",
        provider=provider,
        api_key="k",
        allowed_hosts=["generativelanguage.googleapis.com"],
        transport=httpx.MockTransport(handler),
        sleep=_noop,
        retry=RetryPolicy(attempts=3, backoff_sec=0),
        **kw,
    )


async def test_one_stall_is_retried_once_and_the_second_answer_is_used():
    h = SlowThenFast(slow=1)
    async with _llm(h, stall_seconds=0.05, stall_retries=1) as llm:
        assert await llm.complete("a") == "ok"
    assert h.sent == 2 and llm.stalls == 1


async def test_two_stalls_raise_llm_stalled_without_using_the_normal_retries():
    h = SlowThenFast(slow=5)
    async with _llm(h, stall_seconds=0.05, stall_retries=1) as llm:
        with pytest.raises(LLMStalled) as info:
            await llm.complete("a")
    assert h.sent == 2  # 처음 1번 + 다시 1번 (retries.attempts 3 과 무관)
    exc = info.value
    assert isinstance(exc, Stalled) and isinstance(exc, LLMTimeout) and exc.code == "stall"


async def test_retries_zero_means_a_single_try():
    h = SlowThenFast(slow=5)
    async with _llm(h, stall_seconds=0.05, stall_retries=0) as llm:
        with pytest.raises(LLMStalled):
            await llm.complete("a")
    assert h.sent == 1


async def test_local_provider_ignores_the_stall_limit():
    h = SlowThenFast(slow=1, delay=0.2)
    async with _llm(h, provider="mlx", base="http://127.0.0.1:8080/v1", stall_seconds=0.05) as llm:
        assert llm.stall_seconds is None
        assert await llm.complete("a") == "ok"
    assert h.sent == 1


async def test_no_stall_limit_by_default():
    async with _llm(SlowThenFast(slow=0)) as llm:
        assert llm.stall_seconds is None


def test_a_stall_does_not_turn_the_ai_status_banner_on():
    assert llm_status.status_for_code("stall") is None
    assert llm_status.failure_label("stall")
