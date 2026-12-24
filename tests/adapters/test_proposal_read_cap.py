"""올린 HWPX 읽기의 격리 자식 동시 실행 상한 (ADR 0113) — 제안서 읽기(`SandboxProposalReader`)에
새로 걸고, 보고서 읽기(`SandboxReportReader`, ADR 0110)는 같은 도우미로 옮겼다(동작은 그대로).

자식 실행 함수(`run_parser`)를 느린 가짜로 바꿔 실제로 동시에 뜨는 수를 센다. 맨 아래 하나만 실제
자식 프로세스로 읽는다. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from rra.adapters.parsing import proposal_hwpx, report_hwpx
from rra.adapters.parsing._gate import ParseGate
from rra.adapters.parsing.proposal_hwpx import SandboxProposalReader
from rra.adapters.parsing.report_hwpx import SandboxReportReader
from rra.adapters.sources._sandbox import ParseRejected, ParseTimeout
from rra.application.ports.proposal_reader import READ_CODES, ProposalUnreadable
from rra.application.ports.report_reader import ReportUnreadable
from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
from rra.config_loader import forms_config
from rra.settings import Settings
from tests.fakes_feasibility import proposal_hwpx as fake_proposal
from tests.fakes_reports import report_spec

ROOT_CONFIG = Path(__file__).parents[2] / "config"
FILE = b"PK\x03\x04" + b"x" * 64  # 가짜 자식은 내용을 보지 않는다
HOLD_LIMIT = 10.0  # 가짜 자식이 붙잡는 시간의 안전선 — 상한이 깨져도 시험이 멈춰 서지 않게


@pytest.fixture(scope="module")
def spec():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))["bylaw_annex02"]


class SlowChild:
    """`run_parser` 자리에 끼우는 가짜 자식 — 동시에 떠 있는 수와 뜬 횟수를 센다."""

    def __init__(self, sec: float = 0.3, *, fail: Exception | None = None):
        self.sec, self.fail = sec, fail
        self.now = self.peak = self.calls = 0
        self.release: asyncio.Event | None = None  # 주면 이것이 켜질 때까지 붙잡는다

    async def __call__(self, fd, fmt, limits):
        self.calls += 1
        self.now += 1
        self.peak = max(self.peak, self.now)
        try:
            if self.release is not None:
                await asyncio.wait_for(self.release.wait(), HOLD_LIMIT)
            else:
                await asyncio.sleep(self.sec)
        finally:
            self.now -= 1
        if self.fail is not None:
            raise self.fail
        return {"text": "연구과제명 : 시험 배수 개선 연구", "truncated": False}


def readers(spec, **cap):
    """(읽기 객체, 그 어댑터 모듈, 오류 형) — 제안서·보고서 둘 다 같은 상한을 쓴다."""
    return {
        "proposal": (SandboxProposalReader(spec, **cap), proposal_hwpx, ProposalUnreadable),
        "report": (SandboxReportReader(report_spec(), **cap), report_hwpx, ReportUnreadable),
    }


async def outcome(reader, data: bytes = FILE) -> str:
    try:
        await reader.read(data)
    except (ProposalUnreadable, ReportUnreadable) as exc:
        return exc.code
    return "ok"


# ── 제안서 읽기 ───────────────────────────────────────────
async def test_three_at_once_only_two_children_and_the_third_is_busy(spec, monkeypatch):
    child = SlowChild(0.3)
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=2, queue_wait_sec=0.05)
    got = await asyncio.gather(*(outcome(reader) for _ in range(3)))
    assert sorted(got) == ["busy", "ok", "ok"]
    assert child.peak == 2 and child.calls == 2  # 차례가 오지 않은 읽기는 자식을 띄우지 않았다
    assert await outcome(reader) == "ok"  # 자리가 나면 다시 읽는다


async def test_three_at_once_all_read_when_the_wait_is_long_enough(spec, monkeypatch):
    child = SlowChild(0.05)
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=2, queue_wait_sec=5.0)
    got = await asyncio.gather(*(reader.read(FILE) for _ in range(5)))
    assert [g.title for g in got] == ["시험 배수 개선 연구"] * 5
    assert child.peak == 2 and child.calls == 5


async def test_defaults_are_two_at_once_and_twenty_seconds(spec):
    reader = SandboxProposalReader(spec)
    assert (reader.max_parallel, reader.queue_wait_sec) == (2, 20.0)
    assert isinstance(reader._gate, ParseGate)
    assert (reader._gate.max_parallel, reader._gate.queue_wait_sec) == (2, 20.0)


async def test_busy_is_a_known_code_with_nothing_else_in_the_message(spec, monkeypatch):
    assert "busy" in READ_CODES
    child = SlowChild()
    child.release = asyncio.Event()
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.02)
    first = asyncio.create_task(reader.read(FILE))
    await asyncio.sleep(0.01)
    with pytest.raises(ProposalUnreadable) as err:
        await reader.read(FILE)
    assert err.value.code == "busy" and str(err.value) == "busy"
    assert err.value.__cause__ is None  # 안쪽 오류를 달고 올라오지 않는다
    child.release.set()
    await first


@pytest.mark.parametrize(
    ("fail", "code"),
    [
        (ParseRejected("NotHwpx"), "not_hwpx"),
        (ParseRejected("UnsafeArchive"), "unsafe"),
        (ParseTimeout("시간 상한"), "unreadable"),
    ],
)
async def test_a_refused_file_gives_its_slot_back(spec, monkeypatch, fail, code):
    child = SlowChild(0.0, fail=fail)
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.05)
    for _ in range(4):  # 자리가 샜다면 둘째부터 busy 다
        assert await outcome(reader) == code
    assert child.calls == 4 and child.now == 0


async def test_output_that_is_not_text_gives_its_slot_back(spec, monkeypatch):
    async def odd(fd, fmt, limits):
        return ["글줄이 아니다"]

    monkeypatch.setattr(proposal_hwpx, "run_parser", odd)
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.05)
    assert [await outcome(reader) for _ in range(3)] == ["unreadable"] * 3


async def test_cancelled_reads_leave_no_slot_behind(spec, monkeypatch):
    """읽는 중·기다리는 중에 요청이 끊겨도(작업 취소) 자리가 남지 않는다."""
    child = SlowChild()
    child.release = asyncio.Event()
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=2, queue_wait_sec=5.0)
    running = [asyncio.create_task(reader.read(FILE)) for _ in range(2)]
    await asyncio.sleep(0.01)
    waiting = [asyncio.create_task(reader.read(FILE)) for _ in range(2)]
    await asyncio.sleep(0.01)
    assert child.now == 2 and child.calls == 2
    for task in (waiting[0], running[0]):  # 기다리던 것 하나, 읽던 것 하나가 끊겼다
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await asyncio.sleep(0.01)
    assert child.now == 2 and child.calls == 3  # 남은 기다림이 빈 자리로 들어왔다
    child.release.set()
    done = await asyncio.gather(running[1], waiting[1])
    assert [d.title for d in done] == ["시험 배수 개선 연구"] * 2
    child.release = None
    child.sec = 0.0
    got = await asyncio.gather(*(outcome(reader) for _ in range(2)))
    assert got == ["ok", "ok"] and child.peak == 2  # 두 자리가 모두 살아 있다


async def test_checks_before_the_child_do_not_wait_for_a_turn(spec, monkeypatch):
    """빈 파일·큰 파일·zip 이 아닌 파일은 자리가 꽉 차 있어도 바로 거절된다(busy 가 아니다)."""
    child = SlowChild()
    child.release = asyncio.Event()
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.02)
    read = ReadProposalHwpx(reader, max_bytes=1024)
    holder = asyncio.create_task(read(FILE))
    await asyncio.sleep(0.01)
    early = ((b"", "empty"), (b"PK\x03\x04" + b"x" * 2048, "too_large"), (b"%PDF", "not_hwpx"))
    for data, code in early:
        with pytest.raises(ProposalUnreadable) as err:
            await read(data)
        assert err.value.code == code
    with pytest.raises(ProposalUnreadable) as err:
        await read(FILE)
    assert err.value.code == "busy"
    child.release.set()
    await holder
    assert child.calls == 1


async def test_each_reader_has_its_own_limit(spec, monkeypatch):
    """기능마다 읽기 객체가 하나 — 한 객체의 자리가 차도 다른 객체는 읽는다."""
    child = SlowChild()
    child.release = asyncio.Event()
    monkeypatch.setattr(proposal_hwpx, "run_parser", child)
    one = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.02)
    other = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.02)
    held = [asyncio.create_task(one.read(FILE)), asyncio.create_task(other.read(FILE))]
    await asyncio.sleep(0.01)
    assert child.now == 2  # 서로 막지 않았다
    assert await outcome(one) == "busy" and await outcome(other) == "busy"
    child.release.set()
    await asyncio.gather(*held)


# ── 제안서·보고서 읽기가 같은 상한을 쓴다 (보고서 쪽 동작 불변) ──────────
@pytest.mark.parametrize("which", ["proposal", "report"])
async def test_both_readers_cap_children_the_same_way(spec, monkeypatch, which):
    reader, module, _error = readers(spec, max_parallel=2, queue_wait_sec=0.05)[which]
    child = SlowChild(0.3, fail=ParseRejected("NotHwpx"))
    monkeypatch.setattr(module, "run_parser", child)
    got = await asyncio.gather(*(outcome(reader) for _ in range(3)))
    assert sorted(got) == ["busy", "not_hwpx", "not_hwpx"]
    assert child.peak == 2 and child.calls == 2
    assert isinstance(reader._gate, ParseGate)
    assert (reader.max_parallel, reader.queue_wait_sec) == (2, 0.05)


@pytest.mark.parametrize("which", ["proposal", "report"])
def test_a_reader_built_once_serves_several_event_loops(spec, monkeypatch, which):
    """읽기 객체는 조립 때 한 번 만든다 — 자리가 찼던 적이 있어도 다른 이벤트 루프에서 그대로 쓴다
    (보고서 읽기는 종전에 이 경우 RuntimeError 였다 — 도우미에서 함께 고쳤다)."""
    reader, module, _error = readers(spec, max_parallel=1, queue_wait_sec=0.05)[which]
    child = SlowChild(0.2, fail=ParseRejected("NotHwpx"))
    monkeypatch.setattr(module, "run_parser", child)

    async def crowded() -> list[str]:
        return sorted(await asyncio.gather(outcome(reader), outcome(reader)))

    for _ in range(3):
        assert asyncio.run(crowded()) == ["busy", "not_hwpx"]


# ── 실제 자식 프로세스 — 읽는 중 취소(올리기를 끊음) ──────────────
class StuckChild:
    """실제 격리 자식을 띄우되 처음 `stuck` 번은 입력을 주지 않는다(쓰는 쪽이 열린 파이프) —
    자식은 입력을 기다리며 멈춰 있다. 그 뒤로는 그대로 읽는다."""

    def __init__(self, real, stuck: int = 1):
        self.real, self.stuck, self.calls = real, stuck, 0

    async def __call__(self, fd, fmt, limits):
        self.calls += 1
        if self.calls > self.stuck:
            return await self.real(fd, fmt, limits)
        read_end, write_end = os.pipe()
        try:
            return await self.real(read_end, fmt, limits)
        finally:
            os.close(read_end)
            os.close(write_end)


@pytest.fixture
def child_pids(monkeypatch) -> list[int]:
    """격리 자식이 뜰 때마다 그 pid 를 적는다."""
    pids: list[int] = []
    spawn = asyncio.create_subprocess_exec

    async def spy(*args, **kwargs):
        proc = await spawn(*args, **kwargs)
        pids.append(proc.pid)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spy)
    return pids


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def until(check, what: str) -> None:
    for _ in range(600):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(what)


async def test_cancelling_a_read_kills_its_child_and_returns_the_slot(
    spec, monkeypatch, child_pids
):
    """읽는 중에 작업이 취소되면(올리기를 끊음) 자식을 죽인 뒤에 자리를 반납한다."""
    stuck = StuckChild(proposal_hwpx.run_parser)
    monkeypatch.setattr(proposal_hwpx, "run_parser", stuck)
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=0.05)
    read = ReadProposalHwpx(reader, max_bytes=20 * 1024 * 1024)
    task = asyncio.create_task(read(fake_proposal()))
    await until(lambda: len(child_pids) == 1, "자식이 뜨지 않았다")
    await asyncio.sleep(0.1)
    assert alive(child_pids[0]) and not task.done()  # 자식이 입력을 기다리며 떠 있다
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not alive(child_pids[0])  # 취소가 끝났을 때 자식은 이미 죽고 거둬졌다
    got = await read(fake_proposal())  # 자리가 샜다면 0.05초 뒤 busy 다
    assert got.title == "시험 배수 개선 연구" and len(child_pids) == 2


async def test_cancelling_while_the_blank_form_is_read_leaves_nothing_behind(
    tmp_path, monkeypatch, child_pids
):
    """보고서 읽기는 본문보다 먼저 바탕(빈 양식)을 자식으로 읽는다 — 그 구간에서 취소돼도
    자식·자리가 남지 않고, 바탕은 다음 읽기가 다시 읽는다(반쯤 읽은 바탕을 쓰지 않는다)."""
    from rra.adapters.rendering.form_fill import FormFillRenderer
    from rra.domain.rules import forms as form_rules
    from tests.fakes_reports import REPORT_VALUES, report_form

    form = report_spec()
    (tmp_path / form.original).write_bytes(report_form(form))
    data = FormFillRenderer(tmp_path).render(form, REPORT_VALUES)
    stuck = StuckChild(report_hwpx.run_parser)
    monkeypatch.setattr(report_hwpx, "run_parser", stuck)
    reader = SandboxReportReader(
        form, baseline=tmp_path / form.original, max_parallel=1, queue_wait_sec=0.05
    )
    task = asyncio.create_task(reader.read(data))
    await until(lambda: len(child_pids) == 1, "바탕을 읽는 자식이 뜨지 않았다")
    await asyncio.sleep(0.1)
    assert alive(child_pids[0]) and reader._base is None
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not alive(child_pids[0]) and reader._base is None  # 바탕을 읽었다고 적지 않았다
    got = await reader.read(data)  # 바탕 → 본문, 자리를 한 번에 하나씩 쥔다
    assert got.values == form_rules.normalize(form, REPORT_VALUES)
    assert got.guides_unfiltered is False and reader._base is not None
    assert len(child_pids) == 3 and not any(alive(pid) for pid in child_pids)


async def test_cancelling_while_the_report_body_is_read_keeps_the_blank_form(
    tmp_path, monkeypatch, child_pids
):
    """바탕은 읽었고 본문을 읽는 중에 취소 — 자식·자리가 남지 않고 읽어 둔 바탕은 그대로 쓴다."""
    from rra.adapters.rendering.form_fill import FormFillRenderer
    from tests.fakes_reports import REPORT_VALUES, report_form

    form = report_spec()
    (tmp_path / form.original).write_bytes(report_form(form))
    data = FormFillRenderer(tmp_path).render(form, REPORT_VALUES)
    reader = SandboxReportReader(
        form, baseline=tmp_path / form.original, max_parallel=1, queue_wait_sec=0.05
    )
    assert (await reader.read(data)).recognized  # 바탕까지 읽어 둔다 (자식 2번)
    base = reader._base
    stuck = StuckChild(report_hwpx.run_parser)
    monkeypatch.setattr(report_hwpx, "run_parser", stuck)
    task = asyncio.create_task(reader.read(data))
    await until(lambda: len(child_pids) == 3, "본문을 읽는 자식이 뜨지 않았다")
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not alive(child_pids[2]) and reader._base is base
    assert (await reader.read(data)).recognized and len(child_pids) == 4


# ── 실제 자식 프로세스 ────────────────────────────────────
async def test_real_children_queue_up_and_all_read(spec):
    reader = SandboxProposalReader(spec, max_parallel=1, queue_wait_sec=20.0)
    read = ReadProposalHwpx(reader, max_bytes=20 * 1024 * 1024)
    got = await asyncio.gather(*(read(fake_proposal()) for _ in range(3)))
    assert [g.title for g in got] == ["시험 배수 개선 연구"] * 3
