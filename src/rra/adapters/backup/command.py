"""백업 명령을 따로 띄운 프로세스로 (ADR 0129). 명령과 환경은 조립이 정한다(고정 인자, 사용자 입력
없음). 출력은 버린다 — 경로가 섞여 있다. 시간을 넘기거나 앱이 꺼지면 프로세스를 끝낸다."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Mapping, Sequence

from rra.application.ports.backup_watch import RunResult

logger = logging.getLogger("rra.backup")
BUSY = 75  # `rra db backup --skip-if-busy` 의 종료 코드


class CommandBackup:
    def __init__(self, command: Sequence[str], *, env: Mapping[str, str]) -> None:
        self.command, self.env = list(command), dict(env)

    async def run(self, timeout: float) -> RunResult:
        quiet = asyncio.subprocess.DEVNULL
        try:
            proc = await asyncio.create_subprocess_exec(
                *self.command, stdin=quiet, stdout=quiet, stderr=quiet, env=self.env
            )
        except OSError as exc:
            logger.warning("backup.command.not_started error=%s", type(exc).__name__)
            return "failed"
        try:
            code = await asyncio.wait_for(proc.wait(), timeout)
        except TimeoutError:
            return "timeout"
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()
        if code not in (0, BUSY):
            logger.warning("backup.command.failed code=%d", code)
        return {0: "ok", BUSY: "busy"}.get(code, "failed")  # type: ignore[return-value]
