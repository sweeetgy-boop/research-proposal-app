"""올린 제안서 파일 읽기 포트 (ADR 0094).

`ProposalReaderPort.read(data)` — HWPX 바이트 → 세칙 별지 제2호서식 항목 값(`ParsedProposal`).
구현은 격리 자식 프로세스에서 파일을 연다(보안 B: subprocess 격리·zip 상한·defusedxml). 실패는
`ProposalUnreadable(code)` 하나로만 올라온다 — 메시지에 파일 내용·경로를 넣지 않는다.

code: `empty`(빈 파일) | `not_hwpx`(HWPX 가 아님·깨진 zip) | `too_large`(크기·압축비·항목 수 상한) |
`unsafe`(zip 안의 경로가 위험함) | `unreadable`(그 밖 — 시간·메모리 상한, XML 외부 엔티티 등) |
`busy`(동시에 읽는 파일이 많아 차례가 오지 않았다 — 잠시 뒤 다시, ADR 0113). `busy` 는 파일 탓이
아니다 — 진입점은 422 가 아니라 503 으로 답한다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.proposal_values import ParsedProposal

READ_CODES: tuple[str, ...] = ("not_hwpx", "too_large", "unsafe", "unreadable", "empty", "busy")


class ProposalUnreadable(Exception):
    """올린 파일을 읽지 못함. code 는 READ_CODES 가운데 하나."""

    def __init__(self, code: str):
        code = code if code in READ_CODES else "unreadable"
        super().__init__(code)
        self.code = code


@runtime_checkable
class ProposalReaderPort(Protocol):
    async def read(self, data: bytes) -> ParsedProposal:
        """HWPX 바이트 → 항목 값(origin="upload"). 못 읽으면 ProposalUnreadable."""
        ...
