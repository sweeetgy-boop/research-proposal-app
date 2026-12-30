"""AsyncioTaskRunner — TaskRunner 포트의 asyncio 구현. 루프 안에서만 submit 할 수 있다."""

import asyncio

import pytest

from rra.adapters.runs import AsyncioTaskRunner
from rra.application.ports import TaskRunner


async def test_submit_wait_and_done_cleanup():
    runner = AsyncioTaskRunner()
    assert isinstance(runner, TaskRunner)

    async def work():
        await asyncio.sleep(0.01)
        return 42

    runner.submit("a", work())
    assert runner.is_running("a") and len(runner) == 1
    assert await runner.wait("a") == 42
    assert not runner.is_running("a") and len(runner) == 0


async def test_duplicate_key_is_rejected_and_coroutine_closed():
    runner = AsyncioTaskRunner()

    async def forever():
        await asyncio.sleep(3600)

    runner.submit("a", forever())
    with pytest.raises(ValueError, match="이미 실행 중"):
        runner.submit("a", forever())  # 두 번째 코루틴은 닫혀서 'never awaited' 경고가 없다
    assert runner.cancel("a")
    with pytest.raises(asyncio.CancelledError):
        await runner.wait("a")
    assert not runner.is_running("a")


async def test_cancel_and_wait_on_unknown_keys():
    runner = AsyncioTaskRunner()
    assert runner.cancel("nope") is False
    with pytest.raises(KeyError):
        await runner.wait("nope")


async def test_failure_propagates_through_wait_and_clears():
    runner = AsyncioTaskRunner()

    async def boom():
        raise RuntimeError("x")

    runner.submit("a", boom())
    with pytest.raises(RuntimeError):
        await runner.wait("a")
    assert not runner.is_running("a")


async def test_a_finished_job_makes_room_at_once():
    """작업이 끝을 알리고 끝난 바로 그 차례 — 목록에서 빼는 콜백은 아직 돌지 않았다."""
    runner, told, let = AsyncioTaskRunner(), asyncio.Event(), asyncio.Event()

    async def first():
        await asyncio.sleep(0)
        told.set()  # 기다리던 쪽이 콜백보다 먼저 깨어난다

    async def second():
        await let.wait()
        return "둘째"

    runner.submit("a", first())
    await told.wait()
    assert "a" in runner._tasks  # 이 시험이 보려는 틈이 맞다
    assert not runner.is_running("a") and len(runner) == 0
    runner.submit("a", second())
    await asyncio.sleep(0)  # 첫 작업의 늦은 콜백이 돈다 — 둘째를 목록에서 지우지 않는다
    assert runner.is_running("a") and len(runner) == 1
    waiting = asyncio.ensure_future(runner.wait("a"))
    let.set()
    assert await waiting == "둘째"


def test_submit_outside_a_loop_is_an_error():
    runner = AsyncioTaskRunner()

    async def noop():
        return None

    coro = noop()
    with pytest.raises(RuntimeError):
        runner.submit("a", coro)
    coro.close()
