"""ReportReaderPort 구현 — 올린 보고서 HWPX → 세칙 별지 제6호서식 항목 값 (ADR 0110).

별지 제2호 읽기(`proposal_hwpx.SandboxProposalReader`)와 같은 길이다: 파일은 격리 자식 프로세스
(`adapters/sources/_sandbox.run_parser`)에서만 연다 — 보안 B: subprocess 격리(최소 환경·시간·메모리·
출력 상한), zip 상한(항목 수·크기·압축비·경로), XML 은 defusedxml. 다른 점은 자식이 글줄이 아니라
**단락·표 짜임**(`report_hwpx` 파서 — `_report_worker`)을 돌려준다는 것 하나다. 짜임을 항목에 옮기는
규칙은 `domain/rules/report_upload`(순수 함수).

`baseline` 은 양식 원본 파일 경로(있으면) — 빈 양식을 같은 자식 파서·같은 규칙으로 한 번 읽어 두고
(처음 쓸 때, 파일이 바뀌면 다시) 인쇄된 안내 글을 값에서 거른다. 원본이 없거나 읽지 못하면 거르지
않는다(읽기는 계속된다).

실패는 `ReportUnreadable(code)` 하나로만 — 메시지에 파일 내용·경로를 넣지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import tempfile
from pathlib import Path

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
from rra.domain.models.report_upload import RawRead, ReportRead
from rra.domain.rules import report_upload as rules

logger = logging.getLogger("rra.reports")

PARSER = "report_hwpx"  # adapters/sources/_worker.PARSERS — 단락·표 짜임
MAX_BASELINE_BYTES = 50 * 1024 * 1024
# 자식 쪽 예외 이름 → 거절 코드 (글줄 파서와 같은 예외를 쓴다)
_REJECTED = {
    "BadZipFile": "not_hwpx",
    "NotHwpx": "not_hwpx",
    "ArchiveTooLarge": "too_large",
    "LargeZipFile": "too_large",
    "UnsafeArchive": "unsafe",
}


def default_limits(max_bytes: int = 20 * 1024 * 1024) -> SandboxLimits:
    """올린 보고서 한 개의 상한 — 몇 쪽짜리 서식이라 수집 문서보다 좁게 잡는다."""
    return SandboxLimits(
        timeout_sec=30.0,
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
    ):
        self.spec = spec
        self.limits = limits or default_limits()
        self.baseline = Path(baseline) if baseline else None
        self._base: tuple[tuple[int, int], RawRead | None] | None = None

    def __repr__(self) -> str:
        return f"SandboxReportReader({self.spec.id})"

    async def _raw(self, data: bytes) -> RawRead:
        with tempfile.TemporaryFile() as spool:  # noqa: SIM117 — fd 를 자식에 넘긴다
            spool.write(data)
            spool.flush()
            os.lseek(spool.fileno(), 0, os.SEEK_SET)
            try:
                out = await run_parser(spool.fileno(), PARSER, self.limits)
            except ParseRejected as exc:
                raise ReportUnreadable(_REJECTED.get(exc.error, "unreadable")) from None
            except (InputTooLarge, OutputTooLarge):
                raise ReportUnreadable("too_large") from None
            except SandboxError:
                raise ReportUnreadable("unreadable") from None
        if not isinstance(out, dict) or not isinstance(out.get("paras"), list):
            raise ReportUnreadable("unreadable")
        # 칸 찾기는 순수 계산이지만 큰 파일에서는 수백 ms 가 걸린다 — 이벤트 루프 밖에서
        return await asyncio.to_thread(lambda: rules.raw_read(self.spec, rules.layout_from(out)))

    async def _baseline(self) -> RawRead | None:
        """빈 양식을 읽은 것 — 원본이 없거나 읽지 못하면 None(안내 글을 거르지 않는다)."""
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
        try:
            found: RawRead | None = await self._raw(data)
        except ReportUnreadable as exc:
            logger.warning("reports.baseline_unreadable form=%s code=%s", self.spec.id, exc.code)
            found = None
        self._base = (stamp, found)
        return found

    async def read(self, data: bytes) -> ReportRead:
        raw = await self._raw(data)
        base = await self._baseline()
        return await asyncio.to_thread(rules.finish, self.spec, raw, base)
