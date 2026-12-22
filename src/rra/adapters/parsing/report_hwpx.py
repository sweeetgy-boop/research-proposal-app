"""ReportReaderPort 구현 — 올린 보고서 HWPX → 세칙 별지 제6호서식 항목 값 (ADR 0110).

별지 제2호 읽기(`proposal_hwpx.SandboxProposalReader`)와 같은 길이다: 파일은 격리 자식 프로세스
(`adapters/sources/_sandbox.run_parser`)에서만 연다 — 보안 B: subprocess 격리(최소 환경·시간·메모리·
출력 상한), zip 상한(항목 수·크기·압축비·경로), XML 은 defusedxml. 다른 점은 자식(`report_hwpx`
파서 — `_report_worker`)이 파일을 단락·표 짜임으로 읽고 **칸 찾기까지 자식 안에서** 한다는 것이다
(규칙은 `domain/rules/report_upload` — 순수 함수). 서식 등록 정보와 바탕은 자식의 상한 인자
(`SandboxLimits.extra`)로 넘긴다. 부모(이 프로세스)는 결과를 `rules.checked` 로 다시 맞추기만
한다 — 올린 파일이 만드는 계산이 API 프로세스에서 돌지 않는다. 자식이 시간 상한을 넘기면
`unreadable`.

`baseline` 은 양식 원본 파일 경로(있으면) — 빈 양식을 같은 자식·같은 규칙으로 한 번 읽어 두고
(처음 쓸 때, 파일이 바뀌면 다시) 인쇄된 안내 글을 값에서 거르고 주소 anchor 의 기준으로 쓴다.
원본이 없거나 읽지 못하면 거르지 않는다(읽기는 계속되고 결과에 `guides_unfiltered`).

실패는 `ReportUnreadable(code)` 하나로만 — 메시지에 파일 내용·경로를 넣지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from rra.adapters.sources._sandbox import (
    InputTooLarge,
    OutputTooLarge,
    ParseRejected,
    SandboxError,
    SandboxLimits,
    run_parser,
)
from rra.application.ports.report_reader import ReportUnreadable
from rra.domain.models.form import FormSpec
from rra.domain.models.report_upload import ReportRead
from rra.domain.rules import report_upload as rules

logger = logging.getLogger("rra.reports")

PARSER = "report_hwpx"  # adapters/sources/_worker.PARSERS — 단락·표 짜임
MAX_BASELINE_BYTES = 50 * 1024 * 1024
MAX_BASELINE_JSON = (
    80_000  # 바탕은 자식의 명령줄 인자로 넘긴다 — 인자 하나의 길이 상한(128 KB) 안에서
)
# 자식 쪽 예외 이름 → 거절 코드 (글줄 파서와 같은 예외를 쓴다)
_REJECTED = {
    "BadZipFile": "not_hwpx",
    "NotHwpx": "not_hwpx",
    "ArchiveTooLarge": "too_large",
    "LargeZipFile": "too_large",
    "UnsafeArchive": "unsafe",
}


def default_limits(max_bytes: int = 20 * 1024 * 1024, timeout_sec: float = 30.0) -> SandboxLimits:
    """올린 보고서 한 개의 상한 — 몇 쪽짜리 서식이라 수집 문서보다 좁게 잡는다. 시간 상한에는
    파일 읽기와 칸 찾기가 모두 든다."""
    return SandboxLimits(
        timeout_sec=timeout_sec,
        mem_mb=512,
        max_input_mb=max_bytes / (1024 * 1024) + 0.01,
        max_output_mb=8.0,
        max_zip_ratio=100,
        max_zip_entries=500,
        max_text_chars=400_000,
    )


class SandboxReportReader:
    def __init__(
        self,
        spec: FormSpec,
        limits: SandboxLimits | None = None,
        *,
        baseline: Path | str | None = None,
        max_parallel: int = 2,
        queue_wait_sec: float = 20.0,
    ):
        self.spec = spec
        self.limits = limits or default_limits()
        self.baseline = Path(baseline) if baseline else None
        # 격리 자식을 동시에 띄우는 수의 상한 — 값싼 파일 여러 개로 CPU 를 다 쓰지 못하게
        self.max_parallel, self.queue_wait_sec = max_parallel, queue_wait_sec
        self._gate = asyncio.Semaphore(max_parallel)
        self._form = spec.model_dump(mode="json", exclude_defaults=True, by_alias=True)
        self._base: tuple[tuple[int, int], dict[str, Any] | None] | None = None

    def __repr__(self) -> str:
        return f"SandboxReportReader({self.spec.id})"

    async def _child(self, data: bytes, mode: str, base: dict[str, Any] | None) -> dict[str, Any]:
        """자식에서 파일을 읽고 칸을 찾는다 — 돌려주는 것은 자식의 결과 dict."""
        extra = {"form": self._form, "mode": mode, "baseline": base}
        limits = replace(self.limits, extra={**self.limits.extra, **extra})
        try:  # 차례를 기다린다 — 상한 시간 안에 오지 않으면 `busy`
            await asyncio.wait_for(self._gate.acquire(), self.queue_wait_sec)
        except TimeoutError:
            raise ReportUnreadable("busy") from None
        try:
            return await self._run(data, limits)
        finally:
            self._gate.release()

    async def _run(self, data: bytes, limits: SandboxLimits) -> dict[str, Any]:
        with tempfile.TemporaryFile() as spool:  # noqa: SIM117 — fd 를 자식에 넘긴다
            spool.write(data)
            spool.flush()
            os.lseek(spool.fileno(), 0, os.SEEK_SET)
            try:
                out = await run_parser(spool.fileno(), PARSER, limits)
            except ParseRejected as exc:
                raise ReportUnreadable(_REJECTED.get(exc.error, "unreadable")) from None
            except (InputTooLarge, OutputTooLarge):
                raise ReportUnreadable("too_large") from None
            except SandboxError:  # 시간·메모리 상한, 자식 비정상 종료
                raise ReportUnreadable("unreadable") from None
        if not isinstance(out, dict):
            raise ReportUnreadable("unreadable")
        return out

    async def _baseline(self) -> dict[str, Any] | None:
        """빈 양식을 읽은 것(raw_dump 모양) — 원본이 없거나 읽지 못하면 None."""
        path = self.baseline
        if path is None:
            return None
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            if self._base is not None and self._base[0] == stamp:
                return self._base[1]
            if stat.st_size > MAX_BASELINE_BYTES:
                raise OSError("too large")
            data = path.read_bytes()
        except OSError:
            return None
        found: dict[str, Any] | None = None
        try:
            raw = (await self._child(data, "raw", None)).get("raw")
            # 꼴을 다시 보고(자식 출력), 인자 크기 안에 드는 것만 바탕으로 쓴다
            loaded = rules.raw_load(raw)
            if loaded is not None:
                dumped = rules.raw_dump(loaded)
                if len(json.dumps(dumped)) <= MAX_BASELINE_JSON:  # 인자로 가는 꼴(ASCII) 길이
                    found = dumped
                else:  # 바탕 없이 읽는다 — 안내 글을 거르지 못한다
                    logger.warning("reports.baseline_too_large form=%s", self.spec.id)
        except ReportUnreadable as exc:
            logger.warning("reports.baseline_unreadable form=%s code=%s", self.spec.id, exc.code)
        self._base = (stamp, found)
        return found

    async def read(self, data: bytes) -> ReportRead:
        out = await self._child(data, "read", await self._baseline())
        if not isinstance(out.get("read"), dict):
            raise ReportUnreadable("unreadable")
        return rules.checked(self.spec, out["read"])
