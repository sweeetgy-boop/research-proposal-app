"""`SharedProposalPort` 의 메모리 판 — 유스케이스 시험용 (ADR 0128)."""

from __future__ import annotations

from rra.application.ports.shared_proposals import (
    ProposalMissing,
    ProposalOwnerUnseen,
    ProposalUnreadable,
)
from rra.domain.models.shared_proposal import SharedImage, StoredProposal


class MemoryProposals:
    def __init__(self) -> None:
        self.owners: dict[str, dict[str, StoredProposal | None]] = {}  # None = 깨진 제안서
        self.pictures: dict[tuple[str, str, str], tuple[bytes, str]] = {}

    def read(self, owner: str, run_id: str) -> StoredProposal:
        if owner not in self.owners:
            raise ProposalOwnerUnseen(run_id)
        if run_id not in self.owners[owner]:
            raise ProposalMissing(run_id)
        found = self.owners[owner][run_id]
        if found is None:
            raise ProposalUnreadable("ValueError")
        return found

    def owner_of(self, run_id: str) -> str | None:
        return next((o for o, runs in self.owners.items() if run_id in runs), None)

    def picture(self, owner: str, run_id: str, image: SharedImage) -> tuple[bytes, str] | None:
        return self.pictures.get((owner, run_id, image.ref))
