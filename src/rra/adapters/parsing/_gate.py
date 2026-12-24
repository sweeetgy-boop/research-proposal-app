"""격리 자식 파서의 차례 — 동시에 띄우는 자식 수의 상한 (ADR 0110·0113).

올린 파일을 읽는 어댑터(`proposal_hwpx.SandboxProposalReader`·`report_hwpx.SandboxReportReader`)가
자식 프로세스를 띄우기 전에 여기서 차례를 받는다 — 값싼 파일 여러 개로 CPU·메모리를 다 쓰지 못하게.

    gate = ParseGate(max_parallel=2, queue_wait_sec=20.0)
    try:
        async with gate.slot():        # 자리가 날 때까지 기다린다 (온 차례대로)
            out = await run_parser(…)
    except GateBusy:                   # queue_wait_sec 안에 차례가 오지 않았다
        raise …Unreadable("busy")      # 어댑터가 자기 포트의 오류로 바꾼다

- 자리는 `async with` 를 나갈 때 꼭 반납한다 — 정상 끝·예외·취소 모두.
- 기다리는 중에 취소되면(요청이 끊김) 자리를 차지하지 않고 빠진다. 취소와 차례가 같은 순간에
  겹쳐도 자리가 새지 않는다(`asyncio.Semaphore.acquire` 가 받은 자리를 되돌린다).
- `GateBusy` 는 **차례를 기다리다** 시간을 넘긴 것만이다. 자리를 받은 뒤의 시간 상한은 자식의 것
  (`SandboxLimits.timeout_sec`)이고 여기서 재지 않는다.
- 세마포어는 **이벤트 루프마다 하나**다. `asyncio.Semaphore` 는 처음 기다릴 때 그 루프에 묶여, 다른
  루프에서 기다리면 RuntimeError 가 난다 — 읽기 객체는 조립 때 한 번 만들어 오래 쓰므로(시험은
  루프가 여럿이다) 루프별로 따로 둔다. 닫힌 루프의 것은 새 루프가 올 때 치운다. API 프로세스는
  루프가 하나라 상한은 프로세스 전체에 걸린다.

읽기 객체 하나에 문 하나다 — 기능마다 읽기 객체를 하나만 조립해야 상한이 뜻이 있다
(`compose_ext/feasibility.py`·`refine.py`·`reports.py`). 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

__all__ = ["GateBusy", "ParseGate"]


class GateBusy(Exception):
    """차례가 상한 시간 안에 오지 않았다 — 동시에 읽는 파일이 많다."""


class ParseGate:
    def __init__(self, max_parallel: int = 2, queue_wait_sec: float = 20.0):
        if isinstance(max_parallel, bool) or not isinstance(max_parallel, int) or max_parallel < 1:
            raise ValueError("max_parallel 은 1 이상의 정수입니다.")
        if not queue_wait_sec > 0:
            raise ValueError("queue_wait_sec 는 0 보다 커야 합니다.")
        self.max_parallel, self.queue_wait_sec = max_parallel, float(queue_wait_sec)
        self._semaphores: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}
        self._lock = threading.Lock()  # 표를 고칠 때만 (루프가 스레드마다 다를 수 있다)

    def __repr__(self) -> str:
        return f"ParseGate(max_parallel={self.max_parallel}, queue_wait_sec={self.queue_wait_sec})"

    def _semaphore(self) -> asyncio.Semaphore:
        """지금 도는 루프의 세마포어 (없으면 만들고, 닫힌 루프의 것은 치운다)."""
        loop = asyncio.get_running_loop()
        with self._lock:
            found = self._semaphores.get(loop)
            if found is None:
                for old in [known for known in self._semaphores if known.is_closed()]:
                    del self._semaphores[old]
                found = self._semaphores[loop] = asyncio.Semaphore(self.max_parallel)
            return found

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        """자리 하나를 받아 쥔다. 상한 시간 안에 차례가 오지 않으면 `GateBusy`."""
        semaphore = self._semaphore()
        try:
            await asyncio.wait_for(semaphore.acquire(), self.queue_wait_sec)
        except TimeoutError:
            raise GateBusy from None
        try:
            yield
        finally:
            semaphore.release()
