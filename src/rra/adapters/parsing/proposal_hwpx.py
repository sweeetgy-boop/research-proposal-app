"""ProposalReaderPort 구현 — 올린 제안서 HWPX → 세칙 별지 제2호서식 항목 값 (ADR 0094).

파일은 격리 자식 프로세스(`adapters/sources/_sandbox.run_parser`, 등록된 `hwpx` 파서)에서만 연다 —
보안 B: subprocess 격리(최소 환경·시간·메모리·출력 상한), zip 상한(항목 수·크기·압축비·경로),
XML 은 defusedxml(DTD·외부 엔티티 금지). 자식은 글줄만 돌려주고, 글줄을 항목에 옮기는 규칙은
`domain/rules/proposal_values.from_lines`(순수 함수).

바이트는 임시 파일(이름 없음 — 열린 채로 지워진다)에 써서 그 fd 를 자식 stdin 으로 넘긴다. 실패는
`ProposalUnreadable(code)` 하나로만 — 메시지에 파일 내용·경로를 넣지 않는다.

격리 자식을 동시에 띄우는 수에 상한이 있다(ADR 0113 — 보고서 읽기와 같은 도우미 `_gate.ParseGate`):
`max_parallel`(기본 2)개까지만 함께 돌고, 넘는 읽기는 차례를 기다리다 `queue_wait_sec`(기본 20초)
안에 자리가 나지 않으면 `ProposalUnreadable("busy")`. 상한은 **읽기 객체 하나**에 걸린다 — 기능마다
읽기 객체를 하나만 조립한다(타당성 검토서·문서 다듬기가 각자 하나씩, 서로의 상한은 따로다).
"""

from __future__ import annotations

import os
import tempfile
from typing import Any

from rra.adapters.parsing._gate import GateBusy, ParseGate
from rra.adapters.sources._sandbox import (
    InputTooLarge,
    OutputTooLarge,
    ParseRejected,
    SandboxError,
    SandboxLimits,
    run_parser,
)
from rra.application.ports.proposal_reader import ProposalUnreadable
from rra.domain.models.form import FormSpec
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.rules import proposal_values as rules

PARSER = "hwpx"  # adapters/sources/_worker.PARSERS 의 HWPX 본문 파서 (글줄)
# 자식 쪽 예외 이름 → 거절 코드
_REJECTED = {
    "BadZipFile": "not_hwpx",
    "NotHwpx": "not_hwpx",
    "ArchiveTooLarge": "too_large",
    "LargeZipFile": "too_large",
    "UnsafeArchive": "unsafe",
}


def default_limits(max_bytes: int = 20 * 1024 * 1024) -> SandboxLimits:
    """올린 제안서 한 개의 상한 — 제안서는 몇 쪽짜리라 수집 문서보다 좁게 잡는다."""
    return SandboxLimits(
        timeout_sec=30.0,
        mem_mb=512,
        max_input_mb=max_bytes / (1024 * 1024) + 0.01,
        max_output_mb=4.0,
        max_zip_ratio=100,
        max_zip_entries=500,
        max_text_chars=400_000,
    )


class SandboxProposalReader:
    def __init__(
        self,
        spec: FormSpec,
        limits: SandboxLimits | None = None,
        *,
        max_parallel: int = 2,
        queue_wait_sec: float = 20.0,
    ):
        self.spec = spec
        self.limits = limits or default_limits()
        # 격리 자식을 동시에 띄우는 수의 상한 — 값싼 파일 여러 개로 CPU 를 다 쓰지 못하게
        self.max_parallel, self.queue_wait_sec = max_parallel, queue_wait_sec
        self._gate = ParseGate(max_parallel, queue_wait_sec)

    def __repr__(self) -> str:
        return f"SandboxProposalReader({self.spec.id})"

    async def _child(self, data: bytes) -> Any:
        """자식에서 파일을 글줄로 읽는다 — 자리를 쥔 동안에만 자식이 떠 있다."""
        with tempfile.TemporaryFile() as spool:  # noqa: SIM117 — fd 를 자식에 넘긴다
            spool.write(data)
            spool.flush()
            os.lseek(spool.fileno(), 0, os.SEEK_SET)
            try:
                return await run_parser(spool.fileno(), PARSER, self.limits)
            except ParseRejected as exc:
                raise ProposalUnreadable(_REJECTED.get(exc.error, "unreadable")) from None
            except (InputTooLarge, OutputTooLarge):
                raise ProposalUnreadable("too_large") from None
            except SandboxError:
                raise ProposalUnreadable("unreadable") from None

    async def read(self, data: bytes) -> ParsedProposal:
        try:  # 차례를 기다린다 — 상한 시간 안에 오지 않으면 `busy`
            async with self._gate.slot():
                out = await self._child(data)
        except GateBusy:
            raise ProposalUnreadable("busy") from None
        text = out.get("text") if isinstance(out, dict) else None
        if not isinstance(text, str):
            raise ProposalUnreadable("unreadable")
        lines = text.splitlines()
        found = rules.read_lines(self.spec, lines)  # 꼴이 맞지 않는 칸은 빈칸 + unclear (예외 없음)
        values = found.values
        return ParsedProposal(
            origin="upload",
            values=values,
            not_found=found.not_found,
            unclear=found.unclear,
            title=rules.item_text(values, "title"),
            line_count=len(lines),
            truncated=bool(out.get("truncated")),
        )
