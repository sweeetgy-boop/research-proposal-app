"""ProposalReaderPort 구현 — 올린 제안서 HWPX → 세칙 별지 제2호서식 항목 값 (ADR 0094).

파일은 격리 자식 프로세스(`adapters/sources/_sandbox.run_parser`, 등록된 `hwpx` 파서)에서만 연다 —
보안 B: subprocess 격리(최소 환경·시간·메모리·출력 상한), zip 상한(항목 수·크기·압축비·경로),
XML 은 defusedxml(DTD·외부 엔티티 금지). 자식은 글줄만 돌려주고, 글줄을 항목에 옮기는 규칙은
`domain/rules/proposal_values.from_lines`(순수 함수).

바이트는 임시 파일(이름 없음 — 열린 채로 지워진다)에 써서 그 fd 를 자식 stdin 으로 넘긴다. 실패는
`ProposalUnreadable(code)` 하나로만 — 메시지에 파일 내용·경로를 넣지 않는다.
"""

from __future__ import annotations

import os
import tempfile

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
    def __init__(self, spec: FormSpec, limits: SandboxLimits | None = None):
        self.spec = spec
        self.limits = limits or default_limits()

    def __repr__(self) -> str:
        return f"SandboxProposalReader({self.spec.id})"

    async def read(self, data: bytes) -> ParsedProposal:
        with tempfile.TemporaryFile() as spool:  # noqa: SIM117 — fd 를 자식에 넘긴다
            spool.write(data)
            spool.flush()
            os.lseek(spool.fileno(), 0, os.SEEK_SET)
            try:
                out = await run_parser(spool.fileno(), PARSER, self.limits)
            except ParseRejected as exc:
                raise ProposalUnreadable(_REJECTED.get(exc.error, "unreadable")) from None
            except (InputTooLarge, OutputTooLarge):
                raise ProposalUnreadable("too_large") from None
            except SandboxError:
                raise ProposalUnreadable("unreadable") from None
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
