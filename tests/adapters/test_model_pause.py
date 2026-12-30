"""429 로 멈추는 상태는 모델마다 (ADR 0146) — 배포 설정으로 조립한 단계 + 가짜 HTTP·가짜 시계."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from rra.adapters.llm import image_gen
from rra.adapters.llm.image_gen import GeminiImageGenerator
from rra.adapters.llm.openai_compat import OpenAICompatLLM
from rra.adapters.llm.rate_limiter import RateLimiter, limiter_for, reset_registry
from rra.composition import build_ask, build_llm, build_review_budget
from rra.config_loader import llm_config
from rra.settings import Settings
from tests.adapters.test_rate_limiter import FakeClock

LIGHT, MAIN = "light", "main"


@pytest.fixture
def world(tmp_path):
    """(설정, 시계, 보낸 모델, 연결) — connect(llm) 이 가짜 HTTP 와 가짜 시계를 끼운다."""
    reset_registry()
    s = Settings(
        _env_file=None, data_dir=tmp_path, gemini_api_key=SecretStr("gemini-test-not-a-real-key")
    )
    clock = FakeClock()
    cfg = llm_config(s, "slides")
    limiter_for("gemini", **cfg["rate"], clock=clock, sleep=clock.sleep)
    names = {cfg["model"]: LIGHT, llm_config(s, "slides", backup=True)["model"]: MAIN}
    sent: list[str] = []

    def handler(request):
        who = names[json.loads(request.content)["model"]]
        sent.append(who)
        if who == LIGHT:
            return httpx.Response(429, headers={"Retry-After": "20"}, text="slow down")
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"a": 1}'}}]})

    def connect(llm):
        inner = getattr(llm, "_inner", llm)
        inner._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        inner._sleep = clock.sleep
        return llm

    yield s, clock, sent, connect
    reset_registry()


async def test_a_limited_light_model_hands_over_at_once_and_stops_no_other_stage(world):
    s, clock, sent, connect = world
    ask = build_ask(s, "slides")
    connect(ask.argon), connect(ask.backup)
    judge = connect(build_llm(s, stage="judge"))

    async def slides():
        return await ask.ask("p", system="s", check=lambda raw: (raw, None))

    res = await slides()
    assert res.made_by["backup"] is True and res.made_by["tier"] == MAIN
    assert (sent, clock.now) == ([LIGHT, MAIN], 0.0)  # 전: 가벼운 모델 3번, 60초
    assert await judge.complete("p") == '{"a": 1}'
    assert clock.now == 0.0  # 전: 유사과제 판정이 20초를 함께 기다렸다
    # 아직 멈춰 있는 동안의 다음 요청 — 보내지도 기다리지도 않고 main 이 쓴다
    sent.clear()
    assert (await slides()).made_by["tier"] == MAIN
    assert (sent, clock.now) == ([MAIN], 0.0)
    # 멈춤이 풀리면 다시 가벼운 모델부터
    clock.now = 20.0
    sent.clear()
    await slides()
    assert sent == [LIGHT, MAIN]


async def test_each_model_that_answers_counts_once_in_the_daily_limit(world):
    s, _, _, connect = world
    ask = build_ask(s, "slides")
    names = {id(ask.argon): "weak", id(ask.backup): "good"}
    for llm in (ask.argon, ask.backup):
        connect(llm)
        body = {"choices": [{"message": {"content": names[id(llm)]}}]}
        llm._inner._client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r, body=body: httpx.Response(200, json=body))
        )
    before = build_review_budget(s).used()
    res = await ask.ask(
        "p", system="s", check=lambda raw: (raw, None) if raw == "good" else (None, "filtered")
    )
    assert res.value == "good" and res.made_by["backup"] is True
    assert build_review_budget(s).used() - before == 2


# ── 제한기 ────────────────────────────────────────────────
async def test_models_share_the_counts_but_not_the_pause():
    clock = FakeClock()
    shared = RateLimiter(concurrency=1, per_minute=2, clock=clock, sleep=clock.sleep)
    a, b = shared.for_model("a"), shared.for_model("B")
    assert shared.for_model("A") is a and a is not b
    assert a.note_429(30) == 30.0 and a.note_429(None) == 2.0
    assert (b.consecutive_429, b.blocked_until, shared.blocked_until) == (0, 0.0, 0.0)
    await b.acquire()
    b.release()
    assert clock.now == 0.0
    await a.acquire()  # 자기 멈춤 30초
    assert clock.now == 30.0
    waiting = asyncio.create_task(b.acquire())  # 동시 실행 자리는 함께 쓴다
    for _ in range(5):
        await asyncio.sleep(0)
    assert not waiting.done()
    a.release()
    await waiting  # 분당 상한도 함께: 0초·30초에 시작 → 60초까지
    b.release()
    assert clock.now == 60.0


async def test_a_paused_model_does_not_hold_the_shared_slots():
    gate = asyncio.Event()

    async def sleep(_):
        await gate.wait()
        now[0] = 100.0

    now = [0.0]
    shared = RateLimiter(concurrency=2, per_minute=0, clock=lambda: now[0], sleep=sleep)
    a, b = shared.for_model("a"), shared.for_model("b")
    a.note_429(20)
    paused = [asyncio.create_task(a.acquire()) for _ in range(4)]
    for _ in range(5):
        await asyncio.sleep(0)
    await asyncio.wait_for(b.acquire(), 1)
    b.release()
    gate.set()
    for _ in range(4):
        done, _ = await asyncio.wait(paused, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            paused.remove(task)
            a.release()
        if not paused:
            break
    assert not paused


async def test_image_backoff_goes_back_to_the_start_after_a_success():
    """전에는 글 단계의 성공이 연속 횟수를 되돌렸다 — 나눈 뒤에는 그림이 스스로 되돌린다."""
    lane = RateLimiter(concurrency=1, per_minute=0, backoff_base_sec=0.0).for_model("img")
    png = {"inlineData": {"mimeType": "image/png", "data": "iVBORw0KGgo="}}
    replies = [
        httpx.Response(429, headers={"Retry-After": "0"}),
        httpx.Response(200, json={"candidates": [{"content": {"parts": [png]}}]}),
    ]
    gen = GeminiImageGenerator(
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="k",
        model="img",
        allowed_hosts=["generativelanguage.googleapis.com"],
        limiter=lane,
        transport=httpx.MockTransport(lambda r: replies.pop(0)),
    )
    await gen._post("https://generativelanguage.googleapis.com/x", {})
    assert lane.consecutive_429 == 0 and not replies


# ── 취소 — 어느 길로 나가도 함께 쓰는 자리가 돌아온다 ─────
GOOGLE = "https://generativelanguage.googleapis.com/v1beta"


class _SlowBody(httpx.AsyncByteStream):
    def __init__(self, reached: asyncio.Event):
        self.reached = reached

    async def __aiter__(self):
        yield b"{"
        self.reached.set()
        await asyncio.Event().wait()


def _caller(kind: str, where: str, reached: asyncio.Event, limiter: RateLimiter):
    """(보내는 일, 쉬는 함수) — where 에서 멈춰 서서 reached 를 켠다."""

    async def handler(request):
        if where == "sending":
            reached.set()
            await asyncio.Event().wait()
        if where == "reading":
            return httpx.Response(200, stream=_SlowBody(reached))
        if where == "lost":
            raise httpx.ConnectError("끊김")
        return httpx.Response(503, text="busy")

    async def rest(_):
        reached.set()
        await asyncio.Event().wait()

    common = dict(allowed_hosts=["generativelanguage.googleapis.com"], limiter=limiter)
    common["transport"] = httpx.MockTransport(handler)
    if kind == "image":
        gen = GeminiImageGenerator(base_url=GOOGLE, api_key="k", model="img", **common)
        return gen._post(f"{GOOGLE}/x", {}), rest
    llm = OpenAICompatLLM(
        f"{GOOGLE}/openai", "m", provider="gemini", api_key="k", sleep=rest, **common
    )
    return llm.complete("p"), rest


@pytest.mark.parametrize("where", ["sending", "reading", "resting", "lost"])
@pytest.mark.parametrize("kind", ["image", "text"])
async def test_a_cancelled_call_gives_its_slot_back_exactly_once(kind, where, monkeypatch):
    shared = RateLimiter(concurrency=2, per_minute=0)
    for _ in range(3):  # 자리보다 많이 취소해도 남는다
        reached = asyncio.Event()
        call, rest = _caller(kind, where, reached, shared.for_model(kind))
        with monkeypatch.context() as m:
            if kind == "image":
                m.setattr(image_gen, "asyncio", SimpleNamespace(sleep=rest))
            task = asyncio.create_task(call)
            await asyncio.wait_for(reached.wait(), 2)
            held = 0 if where in ("resting", "lost") else 1  # 쉬는 동안에는 쥐지 않는다
            assert shared._sem()._value == 2 - held
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        assert shared._sem()._value == 2  # 덜 돌려주지도, 두 번 돌려주지도 않는다
