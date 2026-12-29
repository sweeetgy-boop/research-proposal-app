"""공유하는 제안서를 읽는 포트 (ADR 0128) — **읽기만** 한다. 구현은 생성·그림 잠금을 잡거나 보지
않고 상태 파일을 고치지 않는다. 임시 저장(작업 사본)은 읽지 않는다.

없음과 못 읽음을 나눈다 — 없는 제안서의 공유·의견은 정리가 지우지만 못 읽는 것은 지우지 않는다.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from rra.domain.models.shared_proposal import SharedImage, StoredProposal


class ProposalMissing(LookupError):
    """그 소유자에게 그런 제안서가 없다(지워졌다)."""


class ProposalOwnerUnseen(LookupError):
    """소유자의 저장 자리째 보이지 않는다 — 지워졌다고 볼 수 없다."""


class ProposalUnreadable(RuntimeError):
    """있지만 읽지 못한다(깨진 파일·디스크 오류). 메시지는 오류 종류 이름뿐."""


@runtime_checkable
class SharedProposalPort(Protocol):
    def read(self, owner: str, run_id: str) -> StoredProposal:
        """저장된 지금 버전. ProposalMissing·ProposalOwnerUnseen·ProposalUnreadable."""
        ...

    def owner_of(self, run_id: str) -> str | None:
        """그 번호의 제안서를 가진 소유자 — 못 읽는 제안서도 있는 것으로 본다."""
        ...

    def picture(self, owner: str, run_id: str, image: SharedImage) -> tuple[bytes, str] | None:
        """(바이트, 형식). 사진은 칸에 보이는 부분만 잘라서. 없거나 못 읽으면 None."""
        ...
