"""PeriodicalPrinterPort 구현 — 서버의 크로미움으로 PDF 를 찍는다 (ADR 0147).

브라우저는 찍을 때만 띄우고 끝나면 내린다. 따로 띄운 파이썬 자식(`_print_worker`)이 브라우저를 몰고,
자식에는 최소 환경 변수만 간다 — 서버의 키는 넘어가지 않는다(보안 D). 한 번에 하나만 찍고,
기다림과 인쇄에 저마다 시간 상한이 있다. 실패의 까닭은 `PrintFailed` 의 글로만 알리고, 로그에는
이름만 남긴다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import sys
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path

import rra
from rra.adapters.parsing._gate import GateBusy, ParseGate
from rra.application.ports.periodical_print import Printed, PrintFailed
from rra.domain.models.periodical import Overflow

logger = logging.getLogger("rra.periodicals")
WORKER = "rra.adapters.printing._print_worker"
_BOOT = (
    "import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); "
    "runpy.run_module(sys.argv.pop(1), run_name='__main__', alter_sys=True)"
)
HOME = "rra-print-"  # 자식의 임시 폴더. 끝나면 지운다
STALE_SEC = 3600.0
MAX_HTML = 40 * 1024 * 1024
MAX_PDF = 40 * 1024 * 1024
MESSAGES = {
    "busy": "다른 보고서의 PDF 를 만들고 있습니다. 잠시 뒤 다시 해 주십시오.",
    "timeout": "PDF 를 정해진 시간 안에 만들지 못했습니다. 다시 해 주십시오.",
    "no_browser": "서버에 PDF 를 만드는 프로그램이 없습니다. 관리자에게 알려 주십시오.",
    "browser_failed": "PDF 를 만드는 프로그램이 뜨지 않았습니다. 관리자에게 알려 주십시오.",
    "request_blocked": "보고서에 바깥 자료를 부르는 내용이 있어 PDF 를 만들지 않았습니다.",
    "too_large": "보고서가 너무 커서 PDF 를 만들지 못했습니다.",
    "crashed": "PDF 를 만들지 못했습니다. 다시 해 주십시오.",
}


def default_browsers() -> Path:
    """Playwright 가 브라우저를 두는 곳 — 환경 변수가 있으면 그 폴더."""
    if given := os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        return Path(given)
    base = "Library/Caches" if sys.platform == "darwin" else ".cache"
    return Path.home() / base / "ms-playwright"


def sweep() -> None:
    """찍는 중에 서버가 꺼져 남은 임시 폴더를 지운다. 다른 서버가 지금 찍고 있는 것은 두도록
    한 시간이 지난 내 것만."""
    for left in Path(tempfile.gettempdir()).glob(f"{HOME}*"):
        try:
            told = left.lstat()
            if told.st_uid == os.getuid() and time.time() - told.st_mtime > STALE_SEC:
                shutil.rmtree(left, ignore_errors=True)  # 바로 가기는 따라가지 않는다
        except OSError:
            continue


class ChromiumPrinter:
    """`sandbox` 를 끄는 것은 이름 공간을 막아 둔 리눅스(CI)뿐이다."""

    def __init__(self, *, browsers: Path | None = None, timeout_sec: float = 60.0,
                 queue_wait_sec: float = 60.0, sandbox: bool = True,
                 command: Sequence[str] = ()):  # fmt: skip
        """`command` 는 자식의 명령줄 — 시험이 다른 자식을 넣을 때만 쓴다."""
        sweep()
        self._browsers = browsers
        self._timeout = timeout_sec
        root = str(Path(rra.__file__).resolve().parent.parent)
        options = json.dumps({"sandbox": sandbox})
        self._command = tuple(command) or (
            sys.executable, "-I", "-c", _BOOT, root, WORKER, options,
        )  # fmt: skip
        self._gate = ParseGate(1, queue_wait_sec)

    async def pdf(self, html: str) -> Printed:
        data = html.encode("utf-8")
        if len(data) > MAX_HTML:
            raise _failed("too_large")
        try:
            async with self._gate.slot():
                raw = await self._run(data)
        except GateBusy:
            raise _failed("busy") from None
        return _read(raw)

    def _env(self, home: str) -> dict[str, str]:
        return {
            "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "PATH": os.defpath,
            "HOME": home, "TMPDIR": home,
            "PLAYWRIGHT_BROWSERS_PATH": str(self._browsers or default_browsers()),
        }  # fmt: skip

    async def _run(self, data: bytes) -> bytes:
        with tempfile.TemporaryDirectory(prefix=HOME, ignore_cleanup_errors=True) as home:
            child = await asyncio.create_subprocess_exec(
                *self._command,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, env=self._env(home), cwd=home,
                start_new_session=True,
            )  # fmt: skip
            try:
                out, _ = await asyncio.wait_for(child.communicate(data), self._timeout)
            except TimeoutError:
                raise _failed("timeout") from None
            finally:  # 시간을 넘기거나 요청이 끊겨도 남기지 않는다. 브라우저는 관이 닫히면 끝난다
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                await child.wait()
        if child.returncode != 0:
            raise _failed("crashed")
        return out


def _failed(code: str) -> PrintFailed:
    logger.warning("periodicals.print_failed code=%s", code)
    return PrintFailed(MESSAGES[code])


def _read(raw: bytes) -> Printed:
    head, _, pdf = raw.partition(b"\n")
    try:
        told = json.loads(head)
        if not told["ok"]:
            code = str(told.get("error"))
            raise _failed(code if code in MESSAGES else "crashed")
        overflows = tuple(
            Overflow(slot=slot, by_px=by, longest=most) for slot, by, most in told["overflows"]
        )
        lines = int(told.get("lead_lines", 0))
    except (ValueError, KeyError, TypeError):
        raise _failed("crashed") from None
    if not pdf.startswith(b"%PDF-"):
        raise _failed("crashed")
    if len(pdf) > MAX_PDF:
        raise _failed("too_large")
    return Printed(pdf, overflows, lines)
