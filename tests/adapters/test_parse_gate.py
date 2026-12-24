"""격리 자식 파서의 차례 `adapters/parsing/_gate.ParseGate` (ADR 0113) — 가짜 작업으로만 본다
(자식 프로세스를 띄우지 않는다). 동시에 도는 수·차례·기다림 상한·취소·예외·여러 이벤트 루프."""

from __future__ import annotations

import asyncio
import time

import pytest

from rra.adapters.parsing._gate import GateBusy, ParseGate


class Counter:
    """실제로 동시에 도는 수를 센다."""

    def __init__(self) -> None:
        self.now = 0
        self.peak = 0
        self.order: list[int] = []

    async def work(self, gate: ParseGate, n: int, sec: float = 0.02) -> int:
        async with gate.slot():
            self.now += 1
            self.peak = max(self.peak, self.now)
            self.order.append(n)
            try:
                await asyncio.sleep(sec)
            finally:
                self.now -= 1
        return n


async def free_slots(gate: ParseGate) -> int:
    """지금 바로 쥘 수 있는 자리 수 — 쥐어 보고 모두 돌려준다."""
    quick = ParseGate(gate.max_parallel, 0.01)
    quick._semaphores = gate._semaphores  # 같은 자리를 본다 (기다림 상한만 짧게)
    held = []
    try:
        for _ in range(gate.max_parallel + 1):
            cm = quick.slot()
            try:
                await cm.__aenter__()
            except GateBusy:
                break
            held.append(cm)
    finally:
        for cm in held:
            await cm.__aexit__(None, None, None)
    return len(held)


async def test_at_most_max_parallel_run_together():
    gate, seen = ParseGate(2, 5.0), Counter()
    done = await asyncio.gather(*(seen.work(gate, n) for n in range(7)))
    assert done == list(range(7))
    assert seen.peak == 2 and seen.now == 0
    assert await free_slots(gate) == 2


@pytest.mark.parametrize("limit", [1, 3])
async def test_the_limit_is_the_configured_number(limit):
    gate, seen = ParseGate(limit, 5.0), Counter()
    await asyncio.gather(*(seen.work(gate, n) for n in range(limit * 3)))
    assert seen.peak == limit


async def test_those_over_the_limit_wait_and_run_in_arrival_order():
    gate, seen = ParseGate(1, 5.0), Counter()
    tasks = []
    for n in range(5):  # 하나씩 차례로 줄을 세운다
        tasks.append(asyncio.create_task(seen.work(gate, n, 0.01)))
        await asyncio.sleep(0)
    await asyncio.gather(*tasks)
    assert seen.order == [0, 1, 2, 3, 4] and seen.peak == 1


async def test_waiting_longer_than_the_limit_is_busy_and_takes_no_slot():
    gate = ParseGate(1, 0.05)
    release = asyncio.Event()

    async def hold():
        async with gate.slot():
            await release.wait()

    holder = asyncio.create_task(hold())
    await asyncio.sleep(0)
    started = time.monotonic()
    for _ in range(3):  # 여러 번 넘쳐도 자리 수는 그대로다
        with pytest.raises(GateBusy):
            async with asyncio.timeout(2.0), gate.slot():  # 상한(0.05초)보다 오래 기다리면 실패
                pytest.fail("자리가 없는데 들어왔다")
    assert 0.1 <= time.monotonic() - started < 2.0  # 0.05초씩 세 번 기다렸다
    release.set()
    await holder
    assert await free_slots(gate) == 1
    async with gate.slot():  # 자리가 나면 바로 들어간다
        pass


async def test_busy_is_only_about_waiting_for_a_turn():
    """자리를 받은 뒤의 시간은 재지 않는다 — 오래 걸리는 작업도, 작업이 낸 TimeoutError 도 busy 가
    아니다."""
    gate = ParseGate(1, 0.02)
    async with gate.slot():
        await asyncio.sleep(0.1)  # 기다림 상한보다 길다
    with pytest.raises(TimeoutError):
        async with gate.slot():
            raise TimeoutError("자식의 시간 상한")
    assert await free_slots(gate) == 1


async def test_cancel_while_waiting_takes_no_slot():
    gate = ParseGate(1, 5.0)
    release = asyncio.Event()
    entered: list[str] = []

    async def job(name: str):
        async with gate.slot():
            entered.append(name)
            await release.wait()

    holder = asyncio.create_task(job("holder"))
    await asyncio.sleep(0)
    gone = asyncio.create_task(job("gone"))  # 줄의 맨 앞
    behind = asyncio.create_task(job("behind"))
    await asyncio.sleep(0.01)
    gone.cancel()  # 요청이 끊겼다
    with pytest.raises(asyncio.CancelledError):
        await gone
    release.set()
    await asyncio.gather(holder, behind)
    assert entered == ["holder", "behind"]  # 끊긴 것은 들어오지 않았고 뒤의 것이 차례를 받았다
    assert await free_slots(gate) == 1


async def test_cancel_at_the_moment_the_turn_comes_does_not_leak():
    """자리가 막 넘어온 순간에 취소돼도(같은 루프 한 바퀴 안) 자리가 새지 않는다."""
    gate = ParseGate(1, 5.0)
    first = gate.slot()
    await first.__aenter__()

    async def waiter():
        async with gate.slot():
            pytest.fail("취소됐는데 들어왔다")

    task = asyncio.create_task(waiter())
    await asyncio.sleep(0.01)
    await first.__aexit__(None, None, None)  # 자리가 기다리던 쪽으로 넘어갔다
    task.cancel()  # … 그 쪽이 깨어나기 전에 취소
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await free_slots(gate) == 1


async def test_cancel_while_running_returns_the_slot():
    gate = ParseGate(2, 0.05)
    inside = asyncio.Event()

    async def stuck():
        async with gate.slot():
            inside.set()
            await asyncio.Event().wait()  # 끝나지 않는 읽기

    tasks = [asyncio.create_task(stuck()) for _ in range(2)]
    await inside.wait()
    await asyncio.sleep(0)
    assert await free_slots(gate) == 0
    for task in tasks:
        task.cancel()
    for task in tasks:
        with pytest.raises(asyncio.CancelledError):
            await task
    assert await free_slots(gate) == 2


async def test_an_error_inside_returns_the_slot():
    gate = ParseGate(1, 0.05)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="읽다가 실패"):
            async with gate.slot():
                raise RuntimeError("읽다가 실패")
    assert await free_slots(gate) == 1


async def test_busy_is_not_swallowed_when_the_work_itself_is_busy_elsewhere():
    """안쪽 작업이 다른 문에서 낸 GateBusy 는 그대로 올라오고 바깥 자리는 반납된다."""
    outer, inner = ParseGate(1, 0.05), ParseGate(1, 0.02)
    async with inner.slot():
        with pytest.raises(GateBusy):
            async with asyncio.timeout(2.0), outer.slot(), inner.slot():
                pytest.fail("안쪽 자리가 없는데 들어왔다")
    assert await free_slots(outer) == 1


def test_one_gate_works_across_event_loops():
    """읽기 객체는 조립 때 한 번 만들어 오래 쓴다 — 시험은 루프가 여럿이다. 세마포어 하나를 여러
    루프에서 기다리면 RuntimeError('bound to a different event loop')가 난다."""
    gate = ParseGate(1, 0.05)

    async def crowded() -> str:
        release = asyncio.Event()

        async def hold():
            async with gate.slot():
                await release.wait()

        holder = asyncio.create_task(hold())
        await asyncio.sleep(0)
        try:  # 기다리게 만든다 (이때 세마포어가 루프에 묶인다) — 상한(0.05초)보다 오래면 실패
            async with asyncio.timeout(2.0), gate.slot():
                return "entered"
        except GateBusy:
            return "busy"
        finally:
            release.set()
            await holder

    assert [asyncio.run(crowded()) for _ in range(3)] == ["busy", "busy", "busy"]
    assert len(gate._semaphores) == 1  # 닫힌 루프의 것은 치웠다

    async def after() -> int:
        return await free_slots(gate)

    assert asyncio.run(after()) == 1  # 앞 루프에서 쥔 자리가 남아 있지 않다


@pytest.mark.parametrize(
    ("parallel", "wait"),
    [(0, 20.0), (-1, 20.0), (True, 20.0), (1.5, 20.0), (2, 0), (2, -1.0), (2, float("nan"))],
)
def test_bad_limits_are_refused(parallel, wait):
    with pytest.raises(ValueError):
        ParseGate(parallel, wait)


def test_defaults_match_the_report_reader():
    gate = ParseGate()
    assert (gate.max_parallel, gate.queue_wait_sec) == (2, 20.0)
